#include "Refresh.h"

#include "Edition.h"

#include <fcntl.h>
#include <signal.h>
#include <spawn.h>
#include <sys/file.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;

namespace sidus
{

bool Refresh::isRunning() const
{
    const auto fd = ::open (files.lock.getFullPathName().toRawUTF8(), O_RDONLY | O_CLOEXEC);

    if (fd < 0)
        return false;  // no refresh ever ran

    // The refresh holds an exclusive flock for its whole life. Taking it, even for an
    // instant, may make a refresh starting at that very moment wait: it tries again.
    const auto free = ::flock (fd, LOCK_SH | LOCK_NB) == 0;

    if (free)
        ::flock (fd, LOCK_UN);

    ::close (fd);
    return ! free;
}

juce::var Refresh::status() const
{
    auto parsed = juce::JSON::parse (files.status.loadFileAsString());

    if (parsed.getDynamicObject() == nullptr)
        parsed = juce::var (new juce::DynamicObject());

    parsed.getDynamicObject()->setProperty ("running", isRunning());
    return parsed;
}

Refresh::Files Refresh::forEdition (const juce::File& home, const juce::File& status, const juce::File& lock, const juce::File& log)
{
    Files files { home, status, lock, log, {}, {} };
    files.environment.set ("SIDUS_HOME", home.getFullPathName());

    if (Edition::installed)
    {
        // The installer's Python, with the installer's copy of the sidus package.
        const auto install = Edition::installDir();
        files.command = { install.getChildFile ("runtime/bin/python3").getFullPathName(), "-m", "sidus.setup",
                          "--install-dir", install.getFullPathName(), "--background" };
        files.environment.set ("PYTHONPATH", install.getChildFile ("sidus.whl").getFullPathName());
    }
    else
    {
        files.command = { home.getChildFile (".venv/bin/python").getFullPathName(), "-m", "sidus.refresh", "--background" };
    }

    return files;
}

juce::StringArray Refresh::options (bool reorganise, bool confirmed)
{
    juce::StringArray result;

    if (reorganise)
        result.add ("--reorganise");
    if (confirmed)
        result.add ("--yes");
    return result;
}

juce::String Refresh::start (const juce::StringArray& options) const
{
    if (isRunning())
        return "a refresh is already running";

    if (files.command.isEmpty() || ! juce::File (files.command[0]).existsAsFile())
        return "no Python at " + files.command[0];

    if (! files.home.createDirectory() || ! files.log.getParentDirectory().createDirectory())
        return "cannot create " + files.log.getParentDirectory().getFullPathName();

    // A shell starts the refresh in the background and leaves at once: the refresh is then
    // nobody's child in FL, so it leaves no zombie behind and survives FL quitting.
    std::vector<std::string> args { "/bin/sh", "-c", "cd \"$1\" || exit 1; shift; \"$@\" &", "sidus-refresh",
                                    files.home.getFullPathName().toStdString() };

    for (const auto& arg : files.command)
        args.push_back (arg.toStdString());
    for (const auto& arg : options)
        args.push_back (arg.toStdString());

    std::vector<char*> argv;

    for (auto& arg : args)
        argv.push_back (arg.data());
    argv.push_back (nullptr);

    // The plug-in's environment, with ours instead of any variable of the same name.
    std::vector<std::string> variables;

    for (auto** variable = environ; *variable != nullptr; ++variable)
    {
        const auto entry = juce::String::fromUTF8 (*variable);

        if (! files.environment.containsKey (entry.upToFirstOccurrenceOf ("=", false, false)))
            variables.emplace_back (*variable);
    }

    for (const auto& key : files.environment.getAllKeys())
        variables.push_back ((key + "=" + files.environment[key]).toStdString());

    std::vector<char*> envp;

    for (auto& variable : variables)
        envp.push_back (variable.data());
    envp.push_back (nullptr);

    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attributes;
    posix_spawn_file_actions_init (&actions);
    posix_spawnattr_init (&attributes);
    // Only these three files are passed on: none of FL's own (audio devices, sockets, projects).
    posix_spawnattr_setflags (&attributes, POSIX_SPAWN_CLOEXEC_DEFAULT);
    posix_spawn_file_actions_addopen (&actions, 0, "/dev/null", O_RDONLY, 0);
    posix_spawn_file_actions_addopen (&actions, 1, files.log.getFullPathName().toRawUTF8(), O_WRONLY | O_CREAT | O_APPEND, 0644);
    posix_spawn_file_actions_adddup2 (&actions, 1, 2);

    pid_t shell = 0;
    const auto error = posix_spawn (&shell, "/bin/sh", &actions, &attributes, argv.data(), envp.data());
    posix_spawn_file_actions_destroy (&actions);
    posix_spawnattr_destroy (&attributes);

    if (error != 0)
        return "cannot start /bin/sh: " + juce::String (std::strerror (error));

    int result = 0;

    while (::waitpid (shell, &result, 0) < 0 && errno == EINTR)
    {
    }

    if (! WIFEXITED (result) || WEXITSTATUS (result) != 0)
        return "the shell failed, see " + files.log.getFullPathName();

    return {};
}

bool Refresh::stop() const
{
    if (! isRunning())
        return false;

    // The refresh writes its pid as soon as it holds the lock.
    const auto pid = (int) juce::JSON::parse (files.status.loadFileAsString()).getProperty ("pid", 0);
    return pid > 1 && ::kill (pid, SIGTERM) == 0;
}

} // namespace sidus

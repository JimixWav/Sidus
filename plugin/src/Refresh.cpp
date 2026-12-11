#include "Refresh.h"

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

juce::String Refresh::start (bool reorganise, bool confirmed) const
{
    if (isRunning())
        return "a refresh is already running";

    if (! files.python.existsAsFile())
        return "no Python at " + files.python.getFullPathName();

    files.log.getParentDirectory().createDirectory();

    // A shell starts the refresh in the background and leaves at once: the refresh is then
    // nobody's child in FL, so it leaves no zombie behind and survives FL quitting.
    std::vector<std::string> args { "/bin/sh", "-c",
                                    "cd \"$1\" || exit 1; python=\"$2\"; shift 2; \"$python\" -m sidus.refresh --background \"$@\" &",
                                    "sidus-refresh",
                                    files.home.getFullPathName().toStdString(),
                                    files.python.getFullPathName().toStdString() };
    if (reorganise)
        args.push_back ("--reorganise");
    if (confirmed)
        args.push_back ("--yes");

    std::vector<char*> argv;

    for (auto& arg : args)
        argv.push_back (arg.data());
    argv.push_back (nullptr);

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
    const auto error = posix_spawn (&shell, "/bin/sh", &actions, &attributes, argv.data(), environ);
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

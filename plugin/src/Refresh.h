#pragma once

#include <juce_core/juce_core.h>

namespace sidus
{

/** Starts, follows and stops `sidus.refresh`, the Python chain that brings the map up to date
    with the preset library (src/sidus/refresh.py). In the installed edition it goes through
    `sidus.setup` (src/sidus/setup.py), which installs or checks the Python side first, then
    becomes the refresh: the same process, the same lock, the same progress file.

    The refresh runs in a process of its own, detached from FL Studio: it goes on if FL quits,
    and it inherits none of FL's open files. The plug-in only reads the progress it writes
    (refresh.json). Whether a refresh runs is told by its lock, never by the progress file,
    which a crash or a power cut can leave saying "running". */
class Refresh
{
public:
    struct Files
    {
        juce::File home;                    // SIDUS_HOME: config.toml and data/, the working folder
        juce::File status;                  // data/plugin/refresh.json
        juce::File lock;                    // data/plugin/refresh.lock
        juce::File log;                     // data/logs/refresh.log
        juce::StringArray command;          // the program, then its first arguments
        juce::StringPairArray environment;  // added to the plug-in's own
    };

    /** What the plug-in runs, for its edition (Edition.h). */
    static Files forEdition (const juce::File& home, const juce::File& status, const juce::File& lock, const juce::File& log);

    explicit Refresh (Files f) : files (std::move (f)) {}

    /** True while a refresh holds the lock, whoever started it (a plug-in, a terminal). */
    bool isRunning() const;

    /** The progress file as written by the refresh, plus "running" from the lock. */
    juce::var status() const;

    /** Starts the command in the background, followed by `options`. Returns an empty string,
        or why it did not start. */
    juce::String start (const juce::StringArray& options) const;

    /** The options of a refresh. */
    static juce::StringArray options (bool reorganise, bool confirmed);

    /** Asks the running refresh to stop (SIGTERM). It stops its renders and records "stopped". */
    bool stop() const;

private:
    Files files;
};

} // namespace sidus

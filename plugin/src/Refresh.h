#pragma once

#include <juce_core/juce_core.h>

namespace sidus
{

/** Starts, follows and stops `sidus.refresh`, the Python chain that brings the map up to date
    with the preset library (src/sidus/refresh.py).

    The refresh runs in a process of its own, detached from FL Studio: it goes on if FL quits,
    and it inherits none of FL's open files. The plug-in only reads the progress it writes
    (refresh.json). Whether a refresh runs is told by its lock, never by the progress file,
    which a crash or a power cut can leave saying "running". */
class Refresh
{
public:
    struct Files
    {
        juce::File home;    // the project
        juce::File python;  // .venv/bin/python
        juce::File status;  // data/plugin/refresh.json
        juce::File lock;    // data/plugin/refresh.lock
        juce::File log;     // data/logs/refresh.log
    };

    explicit Refresh (Files f) : files (std::move (f)) {}

    /** True while a refresh holds the lock, whoever started it (a plug-in, a terminal). */
    bool isRunning() const;

    /** The progress file as written by the refresh, plus "running" from the lock. */
    juce::var status() const;

    /** Starts a refresh in the background. Returns an empty string, or why it did not start. */
    juce::String start (bool reorganise, bool confirmed) const;

    /** Asks the running refresh to stop (SIGTERM). It stops its renders and records "stopped". */
    bool stop() const;

private:
    Files files;
};

} // namespace sidus

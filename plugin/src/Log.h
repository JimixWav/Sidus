#pragma once

#include "Edition.h"
#include "PresetLibrary.h"

#include <juce_core/juce_core.h>

namespace sidus
{

/** One line in data/logs/plugin.log, shared by every instance of the plug-in. What happens
    inside FL Studio can only be known from here. Never call it from the audio thread. */
inline void log (const juce::String& message)
{
    struct Shared
    {
        juce::FileLogger logger { Paths { Edition::home() }.logs().getChildFile ("plugin.log"),
                                  "Sidus plug-in loaded", 512 * 1024 };
    };
    static Shared shared;
    shared.logger.logMessage (juce::Time::getCurrentTime().toString (false, true, true, true) + "  " + message);
}

} // namespace sidus

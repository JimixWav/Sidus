#pragma once

#include <juce_core/juce_core.h>

namespace sidus
{

/** Where this build of Sidus keeps its files.

    - The development edition, "Sidus Dev", built and installed on the developer's Mac by
      scripts/plugin.py: the project folder, compiled in (SIDUS_DEV_HOME), with its .venv.
    - The installed edition, "Sidus", from the .pkg of scripts/package.py: each user's
      ~/Library/Application Support/Sidus, and the installer's files in SIDUS_INSTALL_DIR.

    Both editions have their own plug-in codes, so a host can load them side by side. */
struct Edition
{
#if defined (SIDUS_DEV_HOME)
    static constexpr bool installed = false;
    static juce::File home() { return juce::File (SIDUS_DEV_HOME); }
    static juce::File installDir() { return {}; }
#else
    static constexpr bool installed = true;
    static juce::File home()
    {
        return juce::File::getSpecialLocation (juce::File::userApplicationDataDirectory)  // ~/Library
            .getChildFile ("Application Support")
            .getChildFile ("Sidus");
    }
    static juce::File installDir() { return juce::File (SIDUS_INSTALL_DIR); }
#endif
};

} // namespace sidus

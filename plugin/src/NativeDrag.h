#pragma once

#include <juce_gui_basics/juce_gui_basics.h>

namespace nebula
{

/** Starts dragging this file out of the plug-in window, as if it came from the Finder.

    Called when the page reports that the mouse moved with the button down: the button must
    still be down. Returns false, and explains why in `reason`, when no drag could start. */
bool startFileDrag (juce::Component& source, const juce::File& file, juce::String& reason);

} // namespace nebula

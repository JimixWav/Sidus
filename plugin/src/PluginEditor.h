#pragma once

#include "PluginProcessor.h"

#include <juce_gui_extra/juce_gui_extra.h>

namespace sidus
{

/** The plug-in window: a web page (plugin/ui/, built into the plug-in) and the native
    functions it calls. */
class SidusEditor final : public juce::AudioProcessorEditor
{
public:
    explicit SidusEditor (SidusProcessor&);
    ~SidusEditor() override;

    void resized() override;

private:
    using Args = const juce::Array<juce::var>&;
    using Done = juce::WebBrowserComponent::NativeFunctionCompletion;

    juce::WebBrowserComponent::Options options();
    std::optional<juce::WebBrowserComponent::Resource> provide (const juce::String& url) const;
    juce::var describe (int presetId) const;

    SidusProcessor& owner;
    const juce::String language;  // "en" or "fr", for the page and the folder dialog
    std::unique_ptr<juce::FileChooser> chooser;  // the folder dialog, while it is open
    juce::WebBrowserComponent web;  // last: destroyed first, before what its functions use

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (SidusEditor)
};

} // namespace sidus

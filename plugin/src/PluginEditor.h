#pragma once

#include "PluginProcessor.h"

#include <juce_gui_extra/juce_gui_extra.h>

namespace nebula
{

/** The plug-in window: a web page (plugin/ui/) and the native functions it calls. The page is
    read from disk each time the window opens, so it can change without rebuilding. */
class NebulaEditor final : public juce::AudioProcessorEditor
{
public:
    explicit NebulaEditor (NebulaProcessor&);
    ~NebulaEditor() override;

    void resized() override;

private:
    using Args = const juce::Array<juce::var>&;
    using Done = juce::WebBrowserComponent::NativeFunctionCompletion;

    juce::WebBrowserComponent::Options options();
    std::optional<juce::WebBrowserComponent::Resource> provide (const juce::String& url) const;
    juce::var describe (int presetId) const;

    NebulaProcessor& owner;
    juce::WebBrowserComponent web;  // last: destroyed first, before what its functions use

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (NebulaEditor)
};

} // namespace nebula

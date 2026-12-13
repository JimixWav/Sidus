#pragma once

#include <juce_core/juce_core.h>

namespace sidus
{

/** The language of the page: French when FL Studio speaks French, else English. FL Studio
    keeps its own language in its settings, apart from the Mac's (phase 8c, 2026-12-13, NOTES.md);
    in another host, the Mac's language decides. */
namespace Language
{
    /** FL Studio's settings on this Mac, where its menus' language is kept. */
    juce::File flSettings();

    /** FL Studio's "Program language" in its settings (such as "fr"), or empty when unknown. */
    juce::String ofFlStudio (const juce::File& settings);

    /** "fr" for a French language code (fr, fr-CH, fr_FR…), else "en": the page speaks these two. */
    juce::String supported (const juce::String& code);

    /** The page's language: FL Studio's when it is the host and its settings say, else the Mac's. */
    juce::String pick (bool hostIsFlStudio, const juce::File& settings, const juce::String& macLanguage);
}

} // namespace sidus

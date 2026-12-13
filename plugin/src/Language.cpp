#include "Language.h"

namespace sidus
{

juce::File Language::flSettings()
{
    return juce::File::getSpecialLocation (juce::File::userHomeDirectory).getChildFile ("Library/Preferences/Image-Line/reg.xml");
}

juce::String Language::ofFlStudio (const juce::File& settings)
{
    // <Key Name="Shared"><Key Name="Language"><Value Name="Program language" Type="2">fr</Value>,
    // under HKEY_CURRENT_USER/Software/Image-Line: read only, as every file of FL Studio.
    if (! settings.existsAsFile())
        return {};

    const auto root = juce::XmlDocument::parse (settings);
    if (root == nullptr)
        return {};

    std::function<juce::String (const juce::XmlElement&)> find = [&find] (const juce::XmlElement& key) -> juce::String
    {
        for (const auto* child : key.getChildWithTagNameIterator ("Key"))
        {
            if (child->getStringAttribute ("Name") == "Language")
                for (const auto* value : child->getChildWithTagNameIterator ("Value"))
                    if (value->getStringAttribute ("Name") == "Program language")
                        return value->getAllSubText().trim();

            if (const auto found = find (*child); found.isNotEmpty())
                return found;
        }
        return {};
    };
    return find (*root);
}

juce::String Language::supported (const juce::String& code)
{
    return code.trim().toLowerCase().startsWith ("fr") ? "fr" : "en";
}

juce::String Language::pick (bool hostIsFlStudio, const juce::File& settings, const juce::String& macLanguage)
{
    if (hostIsFlStudio)
        if (const auto fl = ofFlStudio (settings); fl.isNotEmpty())
            return supported (fl);

    return supported (macLanguage);
}

} // namespace sidus

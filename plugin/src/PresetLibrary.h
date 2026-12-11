#pragma once

#include <juce_core/juce_core.h>

#include <optional>

namespace nebula
{

/** Where the project keeps its files. Compiled in for now (phase 7 makes it a setting). */
struct Paths
{
    juce::File home;

    juce::File data() const { return home.getChildFile ("data"); }
    juce::File database() const { return data().getChildFile ("nebula.db"); }
    juce::File ui() const { return home.getChildFile ("plugin").getChildFile ("ui"); }
    juce::File logs() const { return data().getChildFile ("logs"); }
    juce::File render (const juce::String& plugin, int presetId) const
    {
        return data().getChildFile ("renders").getChildFile (plugin).getChildFile (juce::String (presetId) + ".flac");
    }
};

struct PresetInfo
{
    int id = 0;
    juce::String plugin;  // adapter name, also the folder of its renders
    juce::String name;
    juce::String path;
};

/** Read-only access to data/nebula.db. Opened for each query: the Python chain may rewrite
    the file at any time, and a query is rare (a click). */
class PresetLibrary
{
public:
    explicit PresetLibrary (juce::File databaseFile) : file (std::move (databaseFile)) {}

    std::optional<PresetInfo> find (int presetId) const;

private:
    juce::File file;
};

} // namespace nebula

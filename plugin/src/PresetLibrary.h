#pragma once

#include <juce_core/juce_core.h>

#include <optional>

namespace sidus
{

/** Where the project keeps its files. Compiled in for now (phase 7 makes it a setting). */
struct Paths
{
    juce::File home;

    juce::File data() const { return home.getChildFile ("data"); }
    juce::File database() const { return data().getChildFile ("sidus.db"); }
    juce::File ui() const { return home.getChildFile ("plugin").getChildFile ("ui"); }
    juce::File logs() const { return data().getChildFile ("logs"); }
    juce::File pluginData() const { return data().getChildFile ("plugin"); }  // written by sidus.mapdata and the plug-in
    juce::File map() const { return pluginData().getChildFile ("map.json"); }
    juce::File favourites() const { return pluginData().getChildFile ("favourites.json"); }
    juce::File python() const { return home.getChildFile (".venv").getChildFile ("bin").getChildFile ("python"); }
    juce::File refreshStatus() const { return pluginData().getChildFile ("refresh.json"); }  // written by sidus.refresh
    juce::File refreshLock() const { return pluginData().getChildFile ("refresh.lock"); }
    juce::File refreshLog() const { return logs().getChildFile ("refresh.log"); }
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

/** Read-only access to data/sidus.db. Opened for each query: the Python chain may rewrite
    the file at any time, and a query is rare (a click). */
class PresetLibrary
{
public:
    explicit PresetLibrary (juce::File databaseFile) : file (std::move (databaseFile)) {}

    std::optional<PresetInfo> find (int presetId) const;

private:
    juce::File file;
};

} // namespace sidus

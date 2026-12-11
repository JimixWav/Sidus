#pragma once

#include <juce_core/juce_core.h>

#include <optional>
#include <vector>

namespace sidus
{

/** The user's favourite presets, by id, in data/plugin/favourites.json.

    Every instance of the plug-in reads the file again before changing it, and replaces it
    in one step: two windows open at once cannot lose each other's favourites. */
class Favourites
{
public:
    explicit Favourites (juce::File jsonFile) : file (std::move (jsonFile)) {}

    /** Sorted ids. An absent or unreadable file means no favourites. */
    std::vector<int> load() const;

    /** Adds or removes one preset. Returns the new list, or nothing if the file could not be written. */
    std::optional<std::vector<int>> set (int presetId, bool favourite);

private:
    static juce::CriticalSection& lock();
    juce::File file;
};

} // namespace sidus

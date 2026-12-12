#pragma once

#include "Favourites.h"
#include "PresetLibrary.h"
#include "Refresh.h"
#include "Setup.h"
#include "PreviewPlayer.h"

#include <juce_audio_processors/juce_audio_processors.h>

#include <atomic>

namespace sidus
{

/** The plug-in: an instrument that plays the stored renders of presets through its own
    output, so that the preview goes through FL Studio's mixer. It ignores incoming notes. */
class SidusProcessor final : public juce::AudioProcessor,
                              private juce::Timer
{
public:
    SidusProcessor();
    ~SidusProcessor() override;

    // Previews, from the message thread -----------------------------------------
    /** Loads the render of this preset in the background and plays it. False if there is none. */
    bool preview (int presetId);
    void stopPreview() { player.stop(); }
    int playingPreset() const { return player.playingPreset(); }

    float getVolumeDb() const { return volume->get(); }
    void setVolumeDb (float db);

    std::uint64_t blocksProcessed() const { return blocks.load(); }
    double hostSampleRate() const { return player.getSampleRate(); }

    const Paths paths;
    PresetLibrary library;
    Favourites favourites;
    Refresh refresh;
    Setup setup;

    /** Whatever the page wants to find again when the project is reopened (JSON text). */
    juce::String getUiState() const { const juce::ScopedLock lock (uiLock); return uiState; }
    void setUiState (const juce::String& state) { const juce::ScopedLock lock (uiLock); uiState = state; }

    // juce::AudioProcessor ------------------------------------------------------
    void prepareToPlay (double sampleRate, int samplesPerBlock) override;
    void releaseResources() override {}
    bool isBusesLayoutSupported (const BusesLayout& layouts) const override;
    void processBlock (juce::AudioBuffer<float>&, juce::MidiBuffer&) override;
    using AudioProcessor::processBlock;

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }

    const juce::String getName() const override { return "Sidus"; }
    bool acceptsMidi() const override { return true; }
    bool producesMidi() const override { return false; }
    bool isMidiEffect() const override { return false; }
    double getTailLengthSeconds() const override { return 0.0; }

    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram (int) override {}
    const juce::String getProgramName (int) override { return {}; }
    void changeProgramName (int, const juce::String&) override {}

    void getStateInformation (juce::MemoryBlock& destData) override;
    void setStateInformation (const void* data, int sizeInBytes) override;

private:
    void timerCallback() override { player.collectGarbage(); }

    juce::AudioParameterFloat* volume = nullptr;  // dB, owned by the processor
    juce::SmoothedValue<float> gain;
    PreviewPlayer player;
    std::atomic<std::uint64_t> blocks { 0 };

    juce::AudioFormatManager formats;
    juce::ThreadPool loader { juce::ThreadPoolOptions{}.withThreadName ("Sidus loader").withNumberOfThreads (1) };
    std::atomic<int> latestRequest { 0 };

    juce::CriticalSection uiLock;  // the host may save the project from another thread
    juce::String uiState;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (SidusProcessor)
};

} // namespace sidus

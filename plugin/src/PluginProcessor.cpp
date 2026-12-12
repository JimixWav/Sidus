#include "PluginProcessor.h"

#include "Edition.h"
#include "Log.h"
#include "PluginEditor.h"

namespace sidus
{

SidusProcessor::SidusProcessor()
    : AudioProcessor (BusesProperties().withOutput ("Output", juce::AudioChannelSet::stereo(), true)),
      paths { Edition::home() },
      library (paths.database()),
      favourites (paths.favourites()),
      refresh (Refresh::forEdition (paths.home, paths.refreshStatus(), paths.refreshLock(), paths.refreshLog())),
      setup (paths, Setup::usualPlaces())
{
    auto parameter = std::make_unique<juce::AudioParameterFloat> (
        juce::ParameterID { "volume", 1 }, "Volume",
        juce::NormalisableRange<float> (-48.0f, 12.0f, 0.1f), 0.0f,
        juce::AudioParameterFloatAttributes().withLabel ("dB"));
    volume = parameter.get();
    addParameter (parameter.release());

    formats.registerBasicFormats();
    startTimer (200);
    log (juce::String ("instance created, ") + (Edition::installed ? "installed" : "development") + " edition "
         + JucePlugin_VersionString + ", home " + paths.home.getFullPathName());
}

SidusProcessor::~SidusProcessor()
{
    stopTimer();
    loader.removeAllJobs (true, 2000);
    log ("instance deleted");
}

void SidusProcessor::setVolumeDb (float db)
{
    volume->beginChangeGesture();
    *volume = juce::jlimit (-48.0f, 12.0f, db);
    volume->endChangeGesture();
}

bool SidusProcessor::preview (int presetId)
{
    const auto info = library.find (presetId);

    if (! info)
    {
        log ("preview: unknown preset " + juce::String (presetId));
        return false;
    }

    const auto file = paths.render (info->plugin, presetId);

    if (! file.existsAsFile())
    {
        log ("preview: no render for " + info->name);
        return false;
    }

    // The newest click wins: a load that finishes after a later click is thrown away.
    const auto request = ++latestRequest;
    const auto rate = player.getSampleRate();
    loader.addJob ([this, file, rate, presetId, request]
    {
        if (request != latestRequest.load())
            return;

        auto clip = loadClip (file, rate, presetId, formats);

        if (clip == nullptr)
        {
            juce::MessageManager::callAsync ([file] { log ("preview: cannot read " + file.getFullPathName()); });
            return;
        }

        if (request == latestRequest.load())
            player.play (std::move (clip));
    });
    return true;
}

void SidusProcessor::prepareToPlay (double sampleRate, int)
{
    player.setSampleRate (sampleRate);
    gain.reset (sampleRate, 0.02);
    gain.setCurrentAndTargetValue (juce::Decibels::decibelsToGain (volume->get()));
}

bool SidusProcessor::isBusesLayoutSupported (const BusesLayout& layouts) const
{
    const auto out = layouts.getMainOutputChannelSet();
    return out == juce::AudioChannelSet::stereo() || out == juce::AudioChannelSet::mono();
}

void SidusProcessor::processBlock (juce::AudioBuffer<float>& buffer, juce::MidiBuffer& midi)
{
    juce::ScopedNoDenormals noDenormals;
    midi.clear();
    buffer.clear();
    blocks.fetch_add (1, std::memory_order_relaxed);

    // Nothing may play into a song that FL Studio is exporting.
    if (isNonRealtime())
    {
        player.silence();
        return;
    }

    gain.setTargetValue (juce::Decibels::decibelsToGain (volume->get(), -48.0f));

    // In short slices, so that a volume change glides instead of jumping.
    constexpr int slice = 32;

    for (int start = 0; start < buffer.getNumSamples(); start += slice)
    {
        const auto count = juce::jmin (slice, buffer.getNumSamples() - start);
        player.render (buffer, start, count, gain.getNextValue());
        gain.skip (count - 1);
    }
}

juce::AudioProcessorEditor* SidusProcessor::createEditor()
{
    return new SidusEditor (*this);
}

void SidusProcessor::getStateInformation (juce::MemoryBlock& destData)
{
    juce::ValueTree state ("Sidus");
    state.setProperty ("volume", volume->get(), nullptr);
    state.setProperty ("ui", getUiState(), nullptr);
    juce::MemoryOutputStream out (destData, false);
    state.writeToStream (out);
}

void SidusProcessor::setStateInformation (const void* data, int sizeInBytes)
{
    const auto state = juce::ValueTree::readFromData (data, (size_t) sizeInBytes);

    if (! state.hasType ("Sidus"))
        return;

    *volume = (float) state.getProperty ("volume", 0.0f);
    setUiState (state.getProperty ("ui", "").toString());
}

} // namespace sidus

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new sidus::SidusProcessor();
}

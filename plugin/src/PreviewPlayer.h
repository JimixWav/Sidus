#pragma once

#include <juce_audio_basics/juce_audio_basics.h>
#include <juce_audio_formats/juce_audio_formats.h>

#include <array>
#include <atomic>
#include <memory>

namespace nebula
{

/** A render, already at the sample rate of the host. */
struct Clip
{
    juce::AudioBuffer<float> audio;  // always two channels
    double sampleRate = 0.0;
    int presetId = 0;

    static std::atomic<int> alive;  // for the tests: every clip must be freed
    Clip() { ++alive; }
    ~Clip() { --alive; }
    Clip (const Clip&) = delete;
    Clip& operator= (const Clip&) = delete;
};

/** Decodes an audio file and converts it to the given rate. Returns null if it cannot be read.
    Slow: never on the audio thread. */
std::unique_ptr<Clip> loadClip (const juce::File& file, double hostRate, int presetId,
                                juce::AudioFormatManager& formats);

/** Plays one render at a time, with short fades so that nothing clicks.

    The audio thread never allocates, frees or locks: a new clip comes in through an atomic
    pointer, and the clips it is done with go out through a FIFO that the message thread
    empties with collectGarbage(). */
class PreviewPlayer
{
public:
    PreviewPlayer() = default;
    ~PreviewPlayer();

    // Message thread or loader thread ----------------------------------------
    void setSampleRate (double rate) { hostRate.store (rate); }
    double getSampleRate() const { return hostRate.load(); }

    /** Starts this clip, replacing the one playing. A clip made for another rate is dropped. */
    void play (std::unique_ptr<Clip> clip);
    /** Fades out what plays, and cancels a clip not started yet. */
    void stop();
    void collectGarbage();

    /** The preset being heard, 0 when silent. */
    int playingPreset() const { return playing.load(); }

    // Audio thread ------------------------------------------------------------
    /** Adds the preview to these samples, multiplied by `gain`. */
    void render (juce::AudioBuffer<float>& buffer, int start, int count, float gain);

    /** Silence now, without a fade: used while the host renders offline. */
    void silence();

    static constexpr double fadeInSeconds = 0.003;
    static constexpr double fadeOutSeconds = 0.010;

private:
    struct Voice
    {
        Clip* clip = nullptr;
        int position = 0;
        int fade = 0;        // samples left in the current fade
        int fadeLength = 1;
        bool fadingOut = false;
    };

    void retire (Voice& voice);
    void mix (Voice& voice, juce::AudioBuffer<float>& buffer, int start, int count, float gain);

    std::atomic<double> hostRate { 44100.0 };
    std::atomic<Clip*> incoming { nullptr };
    std::atomic<bool> stopRequested { false };
    std::atomic<int> playing { 0 };

    Voice current, fading;  // audio thread only

    static constexpr int retiredSize = 64;
    juce::AbstractFifo retiredFifo { retiredSize };
    std::array<Clip*, retiredSize> retired {};
};

} // namespace nebula

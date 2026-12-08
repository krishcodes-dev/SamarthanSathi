/**
 * SoundManager - Generates signals using Web Audio API
 * No external files required.
 */

// Singleton context
let audioCtx: AudioContext | null = null;

// Older Safari only has the prefixed constructor.
type LegacyWindow = Window & { webkitAudioContext?: typeof AudioContext };

const initAudio = (): AudioContext => {
    if (!audioCtx) {
        audioCtx = new (window.AudioContext || (window as LegacyWindow).webkitAudioContext!)();
    }
    return audioCtx;
};

export const playAlertSound = (type = 'default') => {
    try {
        const audioCtx = initAudio();

        // Create oscillator
        const oscillator = audioCtx.createOscillator();
        const gainNode = audioCtx.createGain();

        oscillator.connect(gainNode);
        gainNode.connect(audioCtx.destination);

        // "Glass Ping" Effect
        if (type === 'critical') {
            // Urgent ping (Two tones)
            oscillator.type = 'sine';
            oscillator.frequency.setValueAtTime(880, audioCtx.currentTime); // A5
            oscillator.frequency.exponentialRampToValueAtTime(440, audioCtx.currentTime + 0.5);
            gainNode.gain.setValueAtTime(0.5, audioCtx.currentTime);
            gainNode.gain.exponentialRampToValueAtTime(0.01, audioCtx.currentTime + 0.5);
        } else {
            // Pleasant notification ping
            oscillator.type = 'sine';
            oscillator.frequency.setValueAtTime(523.25, audioCtx.currentTime); // C5
            oscillator.frequency.exponentialRampToValueAtTime(1046.5, audioCtx.currentTime + 0.1); // C6

            gainNode.gain.setValueAtTime(0.3, audioCtx.currentTime);
            gainNode.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + 0.6);
        }

        oscillator.start();
        oscillator.stop(audioCtx.currentTime + 0.6);
    } catch (e) {
        console.warn('Audio playback failed (interaction required first?)', e);
    }
};

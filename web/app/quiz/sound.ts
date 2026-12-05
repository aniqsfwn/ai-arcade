// Quiz Showdown's sound, all made in the browser at no cost: no recordings, so nothing
// copyrighted and nothing to download.
// - Music: a synthesised show groove whose mood follows the show (introduction, question, countdown, reveal,
//   scoreboard, final), scheduled a little ahead on the audio clock so it keeps time.
// - Effects: podium, button selection, answer submitted, countdown tick, time up, correct, wrong, score update, crowd
//   applause, crowd disappointment, victory, defeat and the final announcement (a drum roll and a crash).
// - Voices: the browser's own speech, on-device voices only (text never leaves the PC), each character with a pitch
//   and rate of their own. A paid voice service was left out on purpose.
// - Levels: master, music, effects and voice, and mute, kept in this browser (localStorage).
// Browsers start audio only after the player has clicked or pressed a key: `unlock` is called on the first one.

export type Mood = 'off' | 'intro' | 'question' | 'countdown' | 'reveal' | 'scores' | 'final'
export type Effect = 'podium' | 'select' | 'submit' | 'tick' | 'timeUp' | 'correct' | 'wrong' | 'score' | 'applause'
  | 'aww' | 'victory' | 'defeat' | 'announce'
export type Levels = { master: number, music: number, effects: number, voice: number, muted: boolean }
export type Speaker = 'host' | 'rookie' | 'professor' | 'joker'

const STORE = 'quiz-sound'
const DEFAULTS: Levels = { master: 0.7, music: 0.45, effects: 0.8, voice: 0.85, muted: false }
const BPM = 116
const STEP = 60 / BPM / 4 // a sixteenth note
// a four-chord loop (I, vi, IV, V in C), roots in Hz for the bass and triads for the stabs and pads
const ROOTS = [65.41, 55.0, 43.65, 49.0]
const CHORDS = [[261.63, 329.63, 392.0], [220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 246.94, 293.66]]
/** Each character's voice: pitch and rate on the browser's speech, and which kind of on-device voice they prefer. */
const VOICES: Record<Speaker, { pitch: number, rate: number, prefer: RegExp }> = {
  host: { pitch: 1.15, rate: 1.08, prefer: /zira|aria|jenny|female|susan|hazel/i }, // bright, quick: a presenter
  rookie: { pitch: 1.35, rate: 1.16, prefer: /mark|guy|male|david/i }, // young, eager, a little rushed
  professor: { pitch: 0.92, rate: 0.9, prefer: /zira|hazel|susan|female/i }, // lower, measured
  joker: { pitch: 1.25, rate: 1.0, prefer: /david|george|male/i },
}

export class ShowSound {
  levels: Levels = { ...DEFAULTS }
  mood: Mood = 'off'
  /** For tests: the effects played and lines spoken, most recent last. */
  played: Effect[] = []
  spoken: { who: Speaker, text: string }[] = []
  private ctx: AudioContext | null = null
  private bus: { master: GainNode, music: GainNode, effects: GainNode } | null = null
  private noise: AudioBuffer | null = null
  private clap: AudioBuffer | null = null
  private scheduler: ReturnType<typeof setInterval> | null = null
  private nextStep = 0
  private step = 0

  constructor() {
    try {
      const saved = JSON.parse(globalThis.localStorage?.getItem(STORE) ?? 'null') as Partial<Levels> | null
      if (saved) this.levels = { ...DEFAULTS, ...saved }
    } catch {
      // unreadable settings: the defaults
    }
  }

  get unlocked(): boolean {
    return this.ctx !== null && this.ctx.state === 'running'
  }

  /** Starts audio (call from a click or key press). */
  unlock(): void {
    if (!this.ctx) {
      const Ctx = globalThis.AudioContext ?? (globalThis as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (!Ctx) return
      const ctx = new Ctx()
      const master = ctx.createGain()
      const compressor = ctx.createDynamicsCompressor() // keeps stings and the groove from clipping together
      master.connect(compressor).connect(ctx.destination)
      const music = ctx.createGain()
      const effects = ctx.createGain()
      music.connect(master)
      effects.connect(master)
      this.ctx = ctx
      this.bus = { master, music, effects }
      this.noise = this.makeNoise(2)
      this.clap = this.makeApplause(2.6)
      this.applyLevels()
      const mood = this.mood
      this.mood = 'off'
      this.setMood(mood)
    }
    if (this.ctx.state === 'suspended') void this.ctx.resume()
  }

  setLevels(change: Partial<Levels>): void {
    this.levels = { ...this.levels, ...change }
    try {
      globalThis.localStorage?.setItem(STORE, JSON.stringify(this.levels))
    } catch {
      // private browsing: the levels last for this visit
    }
    this.applyLevels()
    if (this.levels.muted || this.levels.voice === 0) globalThis.speechSynthesis?.cancel()
  }

  private applyLevels(): void {
    if (!this.bus || !this.ctx) return
    const at = this.ctx.currentTime
    const { master, music, effects, muted } = this.levels
    this.bus.master.gain.setTargetAtTime(muted ? 0 : master, at, 0.03)
    this.bus.music.gain.setTargetAtTime(music * 0.55, at, 0.03)
    this.bus.effects.gain.setTargetAtTime(effects, at, 0.03)
  }

  /** The music's mood: 'off' and 'reveal' are silent (the reveal's stings have the stage to themselves). */
  setMood(mood: Mood): void {
    if (mood === this.mood) return
    this.mood = mood
    if (!this.ctx) return
    const playing = mood !== 'off' && mood !== 'reveal'
    if (playing && !this.scheduler) {
      this.nextStep = this.ctx.currentTime + 0.06
      this.step = 0
      this.scheduler = setInterval(() => this.schedule(), 25)
    } else if (!playing && this.scheduler) {
      clearInterval(this.scheduler)
      this.scheduler = null
    }
  }

  private schedule(): void {
    const ctx = this.ctx!
    while (this.nextStep < ctx.currentTime + 0.12) {
      this.musicStep(this.step, this.nextStep)
      this.nextStep += STEP
      this.step++
    }
  }

  /** One sixteenth of the groove. Bar = 16 steps; the chord changes every bar. */
  private musicStep(n: number, at: number): void {
    const out = this.bus!.music
    const s = n % 16
    const bar = Math.floor(n / 16) % 4
    const mood = this.mood
    const full = mood === 'intro' || mood === 'final'
    // drums: kick on the beat (half time in the question), clap on 2 and 4, hats
    if (full || mood === 'scores' ? s % 4 === 0 : s % 8 === 0) this.kick(at, out, full ? 0.9 : 0.6)
    if ((full || mood === 'scores') && (s === 4 || s === 12)) this.noiseHit(at, out, 0.12, 'bandpass', 1500, full ? 0.35 : 0.22)
    const hats = mood === 'countdown' ? 1 : 2 // sixteenths for the countdown's tension, eighths otherwise
    if (s % hats === 0) this.noiseHit(at, out, 0.035, 'highpass', 7000, s % 4 === 2 ? 0.12 : 0.07)
    // bass: the chord's root, on the eighths in the full groove, quarters otherwise
    if (s % (full ? 2 : 4) === 0) {
      const octave = s % 4 === 2 ? 2 : 1
      this.tone(ROOTS[bar]! * octave, at, STEP * 1.6, 'sawtooth', 0.22, out, 420)
    }
    // harmony: stabs off the beat in the full groove; a held pad under the question and the countdown
    if (full && (s === 6 || s === 14)) for (const f of CHORDS[bar]!) this.tone(f, at, STEP * 1.2, 'square', 0.035, out, 2400)
    if ((mood === 'question' || mood === 'countdown' || mood === 'scores') && s === 0) {
      for (const f of CHORDS[bar]!) this.tone(f, at, STEP * 15, 'triangle', 0.05, out, 1800, 0.25)
    }
    if (mood === 'final' && s === 0 && bar === 0) this.noiseHit(at, out, 1.2, 'highpass', 5000, 0.18) // a crash each loop
  }

  play(effect: Effect): void {
    this.played.push(effect)
    if (this.played.length > 200) this.played.shift()
    if (!this.ctx || !this.bus) return
    const at = this.ctx.currentTime + 0.01
    const out = this.bus.effects
    switch (effect) {
      case 'podium': this.tone(660, at, 0.08, 'square', 0.12, out, 3000); this.tone(990, at + 0.07, 0.12, 'square', 0.12, out, 3000); break
      case 'select': this.tone(2000, at, 0.03, 'sine', 0.2, out); this.noiseHit(at, out, 0.02, 'highpass', 3000, 0.15); break
      case 'submit': this.tone(180, at, 0.18, 'sine', 0.45, out, undefined, 0, 90); this.noiseHit(at, out, 0.06, 'lowpass', 900, 0.3); break
      case 'tick': this.tone(1500, at, 0.05, 'sine', 0.3, out); this.tone(3000, at, 0.02, 'sine', 0.08, out); break
      case 'timeUp': this.tone(140, at, 0.7, 'sawtooth', 0.28, out, 1200); this.tone(147, at, 0.7, 'sawtooth', 0.2, out, 1200); break
      case 'correct':
        [1046.5, 1318.5, 1568, 2093].forEach((f, i) => this.tone(f, at + i * 0.07, 0.35, 'triangle', 0.22, out))
        this.noiseHit(at + 0.28, out, 0.5, 'highpass', 8000, 0.08)
        break
      case 'wrong': this.tone(220, at, 0.32, 'sawtooth', 0.22, out, 900, 0, 196); this.tone(185, at + 0.3, 0.55, 'sawtooth', 0.22, out, 800, 0, 150); break
      case 'score': this.tone(988, at, 0.07, 'square', 0.12, out, 4000); this.tone(1319, at + 0.07, 0.22, 'square', 0.12, out, 4000); break
      case 'applause': this.buffer(this.clap!, at, out, 0.55, 'bandpass', 2500); break
      case 'aww': this.aww(at, out); break
      case 'victory':
        [[392, 0], [523.25, 0.16], [659.25, 0.32], [783.99, 0.48]].forEach(([f, t]) => this.tone(f!, at + t!, t === 0.48 ? 1.1 : 0.18, 'sawtooth', 0.16, out, 2600))
        for (const f of [523.25, 659.25, 783.99]) this.tone(f, at + 0.48, 1.1, 'square', 0.05, out, 3000)
        break
      case 'defeat':
        [[311.13, 0], [293.66, 0.38], [277.18, 0.76]].forEach(([f, t]) => this.tone(f!, at + t!, 0.36, 'sawtooth', 0.16, out, 900))
        this.tone(261.63, at + 1.14, 1.0, 'sawtooth', 0.16, out, 900, 0.6)
        break
      case 'announce': this.drumRoll(at, out, 1.4); this.noiseHit(at + 1.4, out, 1.6, 'highpass', 5000, 0.4); this.kick(at + 1.4, out, 1); break
    }
  }

  /** Speaks a line in the character's voice (on-device voices only; none: silently skipped, null). A new line cuts
   * off the one before, so the voice keeps with the captions. The page ends the mouth's talking when it ends. */
  say(who: Speaker, text: string): SpeechSynthesisUtterance | null {
    this.spoken.push({ who, text })
    if (this.spoken.length > 100) this.spoken.shift()
    const synth = globalThis.speechSynthesis
    if (!synth || !this.unlocked || this.levels.muted || this.levels.voice === 0) return null
    const local = synth.getVoices().filter((v) => v.localService && v.lang.toLowerCase().startsWith('en'))
    if (!local.length) return null
    const style = VOICES[who]
    const voice = local.find((v) => style.prefer.test(v.name)) ?? local[0]!
    const line = new SpeechSynthesisUtterance(text)
    line.voice = voice
    line.lang = voice.lang
    line.pitch = style.pitch
    line.rate = style.rate
    line.volume = Math.min(1, this.levels.master * this.levels.voice * 1.2)
    synth.cancel()
    synth.speak(line)
    return line
  }

  dispose(): void {
    if (this.scheduler) clearInterval(this.scheduler)
    this.scheduler = null
    globalThis.speechSynthesis?.cancel()
    void this.ctx?.close()
    this.ctx = null
    this.bus = null
  }

  // ---------------------------------------------------------------------------------------------- the instruments
  private tone(freq: number, at: number, dur: number, type: OscillatorType, gain: number, out: AudioNode,
    lowpass?: number, attack = 0.005, glideTo?: number): void {
    const ctx = this.ctx!
    const osc = ctx.createOscillator()
    osc.type = type
    osc.frequency.setValueAtTime(freq, at)
    if (glideTo) osc.frequency.exponentialRampToValueAtTime(glideTo, at + dur)
    const env = ctx.createGain()
    env.gain.setValueAtTime(0, at)
    env.gain.linearRampToValueAtTime(gain, at + attack)
    env.gain.exponentialRampToValueAtTime(0.0001, at + dur)
    let last: AudioNode = osc
    if (lowpass) {
      const filter = ctx.createBiquadFilter()
      filter.type = 'lowpass'
      filter.frequency.value = lowpass
      osc.connect(filter)
      last = filter
    }
    last.connect(env).connect(out)
    osc.start(at)
    osc.stop(at + dur + 0.05)
  }

  private kick(at: number, out: AudioNode, gain: number): void {
    this.tone(120, at, 0.28, 'sine', gain * 0.8, out, undefined, 0.002, 42)
  }

  private noiseHit(at: number, out: AudioNode, dur: number, type: BiquadFilterType, freq: number, gain: number): void {
    this.buffer(this.noise!, at, out, gain, type, freq, dur)
  }

  private buffer(buffer: AudioBuffer, at: number, out: AudioNode, gain: number, type: BiquadFilterType, freq: number, dur?: number): void {
    const ctx = this.ctx!
    const src = ctx.createBufferSource()
    src.buffer = buffer
    const filter = ctx.createBiquadFilter()
    filter.type = type
    filter.frequency.value = freq
    const env = ctx.createGain()
    const length = dur ?? buffer.duration
    env.gain.setValueAtTime(gain, at)
    env.gain.exponentialRampToValueAtTime(0.0001, at + length)
    src.connect(filter).connect(env).connect(out)
    src.start(at, 0, length)
  }

  private drumRoll(at: number, out: AudioNode, dur: number): void {
    for (let t = 0; t < dur; t += 0.045) this.noiseHit(at + t, out, 0.05, 'bandpass', 1800, 0.05 + 0.25 * (t / dur))
  }

  /** A crowd's "aww": a few voices on a falling, vowel-like sound, with breath. */
  private aww(at: number, out: AudioNode): void {
    const ctx = this.ctx!
    const formant = ctx.createBiquadFilter()
    formant.type = 'bandpass'
    formant.frequency.value = 800
    formant.Q.value = 3
    const env = ctx.createGain()
    env.gain.setValueAtTime(0, at)
    env.gain.linearRampToValueAtTime(0.5, at + 0.15)
    env.gain.exponentialRampToValueAtTime(0.0001, at + 1.5)
    formant.connect(env).connect(out)
    for (const detune of [0, 7, -6, 13, -11]) {
      const osc = ctx.createOscillator()
      osc.type = 'sawtooth'
      osc.frequency.setValueAtTime(250 + detune, at)
      osc.frequency.exponentialRampToValueAtTime(165 + detune, at + 1.4)
      osc.connect(formant)
      osc.start(at)
      osc.stop(at + 1.55)
    }
    this.noiseHit(at, out, 1.2, 'bandpass', 900, 0.08)
  }

  private makeNoise(seconds: number): AudioBuffer {
    const ctx = this.ctx!
    const buffer = ctx.createBuffer(1, Math.floor(ctx.sampleRate * seconds), ctx.sampleRate)
    const data = buffer.getChannelData(0)
    for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1
    return buffer
  }

  /** Applause: a few hundred claps at random times, each a short burst of noise, building and then thinning. */
  private makeApplause(seconds: number): AudioBuffer {
    const ctx = this.ctx!
    const rate = ctx.sampleRate
    const buffer = ctx.createBuffer(1, Math.floor(rate * seconds), rate)
    const data = buffer.getChannelData(0)
    for (let c = 0; c < 420; c++) {
      const t = Math.random() ** 0.8 * seconds * 0.9
      const start = Math.floor(t * rate)
      const length = Math.floor(rate * (0.008 + Math.random() * 0.012))
      const loud = 0.3 + Math.random() * 0.7
      for (let i = 0; i < length && start + i < data.length; i++) {
        data[start + i]! += (Math.random() * 2 - 1) * loud * Math.exp(-i / (length / 4))
      }
    }
    return buffer
  }
}

// Storm, fire, footsteps, doors and drawers, synthesised with the Web Audio API (no recorded files yet).
// Spatial sounds use an HRTF panner, so the fire is heard from the fireplace and a door from where it is.

export class MansionAudio {
  private readonly context: AudioContext
  private readonly master: GainNode
  private readonly noise: AudioBuffer
  private rainGain: GainNode | null = null

  constructor(volume: number) {
    this.context = new AudioContext()
    this.master = this.context.createGain()
    this.master.gain.value = volume
    this.master.connect(this.context.destination)
    const length = this.context.sampleRate * 2
    this.noise = this.context.createBuffer(1, length, this.context.sampleRate)
    const data = this.noise.getChannelData(0)
    let brown = 0
    for (let i = 0; i < length; i++) {
      brown = (brown + 0.02 * (Math.random() * 2 - 1)) / 1.02
      data[i] = brown * 3.5
    }
  }

  /** Browsers only allow sound after the player has clicked or pressed a key. */
  async resume() {
    if (this.context.state !== 'running') await this.context.resume()
  }

  setVolume(volume: number) {
    this.master.gain.setTargetAtTime(volume, this.context.currentTime, 0.1)
  }

  listen(x: number, y: number, z: number, fx: number, fy: number, fz: number) {
    const l = this.context.listener
    const t = this.context.currentTime
    if (l.positionX) {
      l.positionX.setTargetAtTime(x, t, 0.02)
      l.positionY.setTargetAtTime(y, t, 0.02)
      l.positionZ.setTargetAtTime(-z, t, 0.02) // Babylon is left-handed; Web Audio is right-handed
      l.forwardX.setTargetAtTime(fx, t, 0.02)
      l.forwardY.setTargetAtTime(fy, t, 0.02)
      l.forwardZ.setTargetAtTime(-fz, t, 0.02)
    }
  }

  private source(loop = false): AudioBufferSourceNode {
    const node = this.context.createBufferSource()
    node.buffer = this.noise
    node.loop = loop
    return node
  }

  private at(x: number, y: number, z: number): PannerNode {
    const panner = this.context.createPanner()
    panner.panningModel = 'HRTF'
    panner.distanceModel = 'inverse'
    panner.refDistance = 1.2
    panner.rolloffFactor = 1.4
    panner.positionX.value = x
    panner.positionY.value = y
    panner.positionZ.value = -z
    panner.connect(this.master)
    return panner
  }

  /** Steady rain against the windows, gently swelling. */
  startRain() {
    const rain = this.source(true)
    const band = this.context.createBiquadFilter()
    band.type = 'bandpass'
    band.frequency.value = 1400
    band.Q.value = 0.4
    this.rainGain = this.context.createGain()
    this.rainGain.gain.value = 0.18
    const swell = this.context.createOscillator()
    swell.frequency.value = 0.07
    const depth = this.context.createGain()
    depth.gain.value = 0.05
    swell.connect(depth).connect(this.rainGain.gain)
    rain.connect(band).connect(this.rainGain).connect(this.master)
    rain.start()
    swell.start()
  }

  /** Crackling fire at a point in the room. */
  startFire(x: number, y: number, z: number) {
    const out = this.at(x, y, z)
    const bed = this.source(true)
    const low = this.context.createBiquadFilter()
    low.type = 'lowpass'
    low.frequency.value = 500
    const bedGain = this.context.createGain()
    bedGain.gain.value = 0.35
    bed.connect(low).connect(bedGain).connect(out)
    bed.start()
    const crackle = () => {
      if (this.context.state !== 'running') {
        // Built before the player's click: wait, or every pop scheduled meanwhile would sound at once on "Enter".
        setTimeout(crackle, 200)
        return
      }
      const pop = this.source()
      const high = this.context.createBiquadFilter()
      high.type = 'highpass'
      high.frequency.value = 2500 + Math.random() * 3000
      const gain = this.context.createGain()
      const t = this.context.currentTime
      gain.gain.setValueAtTime(0.4 + Math.random() * 0.5, t)
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.03 + Math.random() * 0.05)
      pop.connect(high).connect(gain).connect(out)
      pop.start(t, Math.random(), 0.1)
      setTimeout(crackle, 60 + Math.random() * 400)
    }
    crackle()
  }

  thunder(distance: number) {
    if (this.context.state !== 'running') return
    const t = this.context.currentTime + distance
    const boom = this.source()
    const low = this.context.createBiquadFilter()
    low.type = 'lowpass'
    low.frequency.setValueAtTime(900, t)
    low.frequency.exponentialRampToValueAtTime(90, t + 2.5)
    const gain = this.context.createGain()
    gain.gain.setValueAtTime(0.0001, t)
    gain.gain.exponentialRampToValueAtTime(1.2, t + 0.08)
    gain.gain.exponentialRampToValueAtTime(0.0001, t + 3.5)
    boom.connect(low).connect(gain).connect(this.master)
    boom.start(t, Math.random(), 3.6)
  }

  footstep(speed: number) {
    if (this.context.state !== 'running') return
    const step = this.source()
    const band = this.context.createBiquadFilter()
    band.type = 'bandpass'
    band.frequency.value = 160 + Math.random() * 90
    band.Q.value = 1.5
    const gain = this.context.createGain()
    const t = this.context.currentTime
    gain.gain.setValueAtTime(Math.min(0.9, 0.35 + speed * 0.12), t)
    gain.gain.exponentialRampToValueAtTime(0.001, t + 0.12)
    step.connect(band).connect(gain).connect(this.master)
    step.start(t, Math.random(), 0.15)
  }

  /** A slow creak for doors, a short scrape for drawers, a dull rattle for a locked door. */
  creak(x: number, y: number, z: number, kind: 'door' | 'drawer' | 'locked') {
    if (this.context.state !== 'running') return
    const out = this.at(x, y, z)
    const t = this.context.currentTime
    if (kind === 'door') {
      const saw = this.context.createOscillator()
      saw.type = 'sawtooth'
      saw.frequency.setValueAtTime(110, t)
      saw.frequency.linearRampToValueAtTime(190, t + 0.35)
      saw.frequency.linearRampToValueAtTime(140, t + 0.8)
      const band = this.context.createBiquadFilter()
      band.type = 'bandpass'
      band.frequency.value = 900
      band.Q.value = 6
      const gain = this.context.createGain()
      gain.gain.setValueAtTime(0.0001, t)
      gain.gain.exponentialRampToValueAtTime(0.12, t + 0.1)
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.9)
      saw.connect(band).connect(gain).connect(out)
      saw.start(t)
      saw.stop(t + 1)
      return
    }
    const scrape = this.source()
    const band = this.context.createBiquadFilter()
    band.type = kind === 'drawer' ? 'bandpass' : 'lowpass'
    band.frequency.value = kind === 'drawer' ? 700 : 240
    const gain = this.context.createGain()
    gain.gain.setValueAtTime(kind === 'drawer' ? 0.5 : 0.9, t)
    gain.gain.exponentialRampToValueAtTime(0.001, t + (kind === 'drawer' ? 0.35 : 0.25))
    scrape.connect(band).connect(gain).connect(out)
    scrape.start(t, Math.random(), 0.4)
  }

  /**
   * Short contact sounds, played on the frame the parts meet: a latch clicking free, a door meeting its frame (a dull
   * thud and the latch), a drawer reaching its stop (a soft wooden knock).
   */
  knock(x: number, y: number, z: number, kind: 'latch' | 'shut' | 'stop') {
    if (this.context.state !== 'running') return
    const out = this.at(x, y, z)
    const t = this.context.currentTime
    const burst = (type: BiquadFilterType, frequency: number, level: number, seconds: number, delay = 0) => {
      const noise = this.source()
      const filter = this.context.createBiquadFilter()
      filter.type = type
      filter.frequency.value = frequency
      filter.Q.value = type === 'bandpass' ? 4 : 0.7
      const gain = this.context.createGain()
      gain.gain.setValueAtTime(level, t + delay)
      gain.gain.exponentialRampToValueAtTime(0.001, t + delay + seconds)
      noise.connect(filter).connect(gain).connect(out)
      noise.start(t + delay, Math.random(), seconds + 0.02)
    }
    if (kind === 'latch') burst('bandpass', 3200, 0.35, 0.03)
    if (kind === 'shut') {
      burst('lowpass', 160, 1.1, 0.12)
      burst('bandpass', 2800, 0.3, 0.03, 0.02)
    }
    if (kind === 'stop') burst('lowpass', 420, 0.7, 0.06)
  }

  /** A bracket clock ticking at a point in a room, a little louder on the tick than the tock. */
  startClock(x: number, y: number, z: number) {
    const out = this.at(x, y, z)
    let beat = 0
    const tick = () => {
      if (this.context.state === 'closed') return
      if (this.context.state === 'running') {
        const noise = this.source()
        const band = this.context.createBiquadFilter()
        band.type = 'bandpass'
        band.frequency.value = beat % 2 ? 2100 : 2500
        band.Q.value = 6
        const gain = this.context.createGain()
        const t = this.context.currentTime
        gain.gain.setValueAtTime(beat % 2 ? 0.16 : 0.22, t)
        gain.gain.exponentialRampToValueAtTime(0.001, t + 0.025)
        noise.connect(band).connect(gain).connect(out)
        noise.start(t, Math.random(), 0.04)
        beat++
      }
      setTimeout(tick, 1000)
    }
    tick()
  }

  dispose() {
    void this.context.close()
  }
}

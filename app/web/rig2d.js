/**
 * Antigravity-chan 18-Bone Articulated 2D Skeletal Rig + Spring-Damper Physics Engine
 *
 * Implements classic 2D animation & rigging principles:
 * - Hierarchical FK bone chain (Root -> Torso -> Shoulder -> Forearm -> Hand, Neck -> Head -> Hair/Halo)
 * - Volume-preserving Squash & Stretch (scaleX = 1 / sqrt(scaleY))
 * - Anticipation -> Action -> Overshoot -> Settle keyframing
 * - Overlapping Action (2-4 frame phase lag across torso -> arm -> forearm -> wrist -> hair)
 * - 2nd-order Spring-Damper secondary motion (halo, ahoge, back/side hair, skirt, wrist rings)
 * - Natural blink timing (random + occasional double blink), subtle gaze tracking, lip-sync
 * - Two skins sharing the same 18-bone rig: 'anime' (cel-shaded SVG) and 'pixel' (crisp 16-bit SVG)
 */

const SVG_NS = "http://www.w3.org/2000/svg";

class Spring1D {
  constructor(stiffness = 180, damping = 18, initial = 0) {
    this.k = stiffness;
    this.d = damping;
    this.val = initial;
    this.vel = 0;
  }

  reset(v = 0) {
    this.val = v;
    this.vel = 0;
  }

  step(target, dt) {
    const acc = this.k * (target - this.val) - this.d * this.vel;
    this.vel += acc * dt;
    this.val += this.vel * dt;
    return this.val;
  }
}

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function smoothstep(t) {
  const x = clamp(t, 0, 1);
  return x * x * (3 - 2 * x);
}

function easeOutBack(t, s = 1.7) {
  const x = clamp(t, 0, 1) - 1;
  return 1 + (s + 1) * x * x * x + s * x * x;
}

function createAnimeSvg() {
  return `
<svg viewBox="0 0 240 290" width="240" height="290" xmlns="${SVG_NS}" style="overflow:visible; filter: drop-shadow(0 8px 14px rgba(15,23,52,0.34));">
  <defs>
    <linearGradient id="ag-hair" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f7faff"/>
      <stop offset="68%" stop-color="#dce5f7"/>
      <stop offset="100%" stop-color="#b7c6ee"/>
    </linearGradient>
    <linearGradient id="ag-hair-back" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#cdd8f2"/>
      <stop offset="100%" stop-color="#96a8e0"/>
    </linearGradient>
    <linearGradient id="ag-hoodie" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#e1e9ff"/>
    </linearGradient>
    <linearGradient id="ag-indigo" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2c336b"/>
      <stop offset="100%" stop-color="#171b40"/>
    </linearGradient>
    <linearGradient id="ag-iris" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#07448a"/>
      <stop offset="45%" stop-color="#00b4ff"/>
      <stop offset="100%" stop-color="#8cf6ff"/>
    </linearGradient>
    <linearGradient id="ag-cyan" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#22f0ff"/>
      <stop offset="100%" stop-color="#8f5cff"/>
    </linearGradient>
    <radialGradient id="ag-blush" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#ff6b93" stop-opacity="0.72"/>
      <stop offset="100%" stop-color="#ff6b93" stop-opacity="0"/>
    </radialGradient>
    <filter id="ag-glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2.6" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>

  <!-- ROOT BONE (pivot near feet center: 120, 274) -->
  <g id="bone-root">
    <!-- Back anti-gravity wings -->
    <g id="bone-wing-l">
      <path d="M98,176 C68,150 42,148 34,162 C52,172 68,184 94,192 Z" fill="rgba(56,228,255,0.42)" stroke="#1a2146" stroke-width="2.2" stroke-linejoin="round"/>
      <path d="M96,188 C70,182 54,192 48,205 C66,204 82,200 96,196 Z" fill="rgba(143,92,255,0.44)" stroke="#1a2146" stroke-width="1.8" stroke-linejoin="round"/>
    </g>
    <g id="bone-wing-r">
      <path d="M142,176 C172,150 198,148 206,162 C188,172 172,184 146,192 Z" fill="rgba(56,228,255,0.42)" stroke="#1a2146" stroke-width="2.2" stroke-linejoin="round"/>
      <path d="M144,188 C170,182 186,192 192,205 C174,204 158,200 144,196 Z" fill="rgba(143,92,255,0.44)" stroke="#1a2146" stroke-width="1.8" stroke-linejoin="round"/>
    </g>

    <!-- Back Hair (spring physics follow-through) -->
    <g id="bone-back-hair">
      <path d="M76,102 C68,128 69,156 80,168 C94,174 146,174 160,168 C171,156 172,128 164,102 Z" fill="url(#ag-hair-back)" stroke="#1a2146" stroke-width="2.8" stroke-linejoin="round"/>
    </g>

    <!-- Left Leg & Shin (viewer left) -->
    <g id="bone-leg-l">
      <rect x="96" y="218" width="18" height="28" rx="8" fill="#ffe1d3" stroke="#1a2146" stroke-width="2.5"/>
      <g id="bone-shin-l">
        <path d="M95,238 L115,238 L116,258 L94,258 Z" fill="#1e2450" stroke="#1a2146" stroke-width="2.4" stroke-linejoin="round"/>
        <path d="M91,256 C91,250 116,250 117,258 C118,268 112,272 99,272 C90,272 88,266 91,256 Z" fill="#f7f9ff" stroke="#1a2146" stroke-width="2.6"/>
        <path d="M92,265 L116,265" stroke="#22f0ff" stroke-width="3.2" stroke-linecap="round"/>
      </g>
    </g>

    <!-- Right Leg & Shin (viewer right) -->
    <g id="bone-leg-r">
      <rect x="126" y="218" width="18" height="28" rx="8" fill="#ffe1d3" stroke="#1a2146" stroke-width="2.5"/>
      <g id="bone-shin-r">
        <path d="M125,238 L145,238 L146,258 L124,258 Z" fill="#1e2450" stroke="#1a2146" stroke-width="2.4" stroke-linejoin="round"/>
        <path d="M123,258 C124,250 149,250 149,256 C152,266 150,272 141,272 C128,272 122,268 123,258 Z" fill="#f7f9ff" stroke="#1a2146" stroke-width="2.6"/>
        <path d="M124,265 L148,265" stroke="#22f0ff" stroke-width="3.2" stroke-linecap="round"/>
      </g>
    </g>

    <!-- Skirt / Hem (spring physics) -->
    <g id="bone-skirt">
      <path d="M92,202 L148,202 L160,232 C142,237 98,237 80,232 Z" fill="url(#ag-indigo)" stroke="#1a2146" stroke-width="2.8" stroke-linejoin="round"/>
      <path d="M104,205 L97,233 M120,205 L120,235 M136,205 L143,233" stroke="#11142d" stroke-width="1.8" stroke-linecap="round"/>
      <path d="M82,226 C100,231 140,231 158,226" fill="none" stroke="url(#ag-cyan)" stroke-width="3.2" stroke-linecap="round"/>
    </g>

    <!-- TORSO BONE (pivot at hips: 120, 206) -->
    <g id="bone-torso">
      <!-- Left Arm (behind-shoulder overlap) -->
      <g id="bone-arm-l">
        <path d="M94,160 C84,160 76,168 74,179 L72,193 C72,198 84,199 87,194 L92,179 Z" fill="url(#ag-hoodie)" stroke="#1a2146" stroke-width="2.7" stroke-linejoin="round"/>
        <g id="bone-forearm-l">
          <path d="M73,190 L69,212 C69,217 82,218 84,212 L88,191 Z" fill="url(#ag-indigo)" stroke="#1a2146" stroke-width="2.6" stroke-linejoin="round"/>
          <path d="M69,210 L84,210" stroke="#22f0ff" stroke-width="3.2" stroke-linecap="round"/>
          <g id="bone-ring-l" filter="url(#ag-glow)">
            <ellipse cx="76" cy="212" rx="14" ry="5" fill="none" stroke="url(#ag-cyan)" stroke-width="2.6"/>
          </g>
          <g id="bone-hand-l">
            <circle cx="75" cy="221" r="8.5" fill="#ffe1d3" stroke="#1a2146" stroke-width="2.5"/>
            <path d="M69,221 C67,227 72,230 74,226" fill="#ffe1d3" stroke="#1a2146" stroke-width="2" stroke-linecap="round"/>
          </g>
        </g>
      </g>

      <!-- Main Hoodie Torso -->
      <path d="M92,158 C92,152 148,152 148,158 L153,205 C140,210 100,210 87,205 Z" fill="url(#ag-hoodie)" stroke="#1a2146" stroke-width="2.9" stroke-linejoin="round"/>
      <!-- Indigo chest yoke -->
      <path d="M90,174 L150,174 L152,193 L88,193 Z" fill="url(#ag-indigo)" stroke="#1a2146" stroke-width="2.2"/>
      <!-- Glowing cosmic emblem -->
      <path d="M120,177 L123,183 L129,184 L123,187 L120,192 L117,187 L111,184 L117,183 Z" fill="#22f0ff" filter="url(#ag-glow)"/>
      <!-- Zipper & cyan cords -->
      <line x1="120" y1="158" x2="120" y2="207" stroke="#53609e" stroke-width="2"/>
      <path d="M111,158 C110,168 109,176 111,182" fill="none" stroke="#22f0ff" stroke-width="2.2" stroke-linecap="round"/>
      <path d="M129,158 C130,168 131,176 129,182" fill="none" stroke="#8f5cff" stroke-width="2.2" stroke-linecap="round"/>
      <!-- Hoodie Collar -->
      <path d="M94,154 C104,166 136,166 146,154 C146,148 94,148 94,154 Z" fill="#eef4ff" stroke="#1a2146" stroke-width="2.6" stroke-linejoin="round"/>

      <!-- Right Arm (viewer right, in front for crisp waving/pointing) -->
      <g id="bone-arm-r">
        <path d="M146,160 C156,160 164,168 166,179 L168,193 C168,198 156,199 153,194 L148,179 Z" fill="url(#ag-hoodie)" stroke="#1a2146" stroke-width="2.7" stroke-linejoin="round"/>
        <g id="bone-forearm-r">
          <path d="M167,190 L171,212 C171,217 158,218 156,212 L152,191 Z" fill="url(#ag-indigo)" stroke="#1a2146" stroke-width="2.6" stroke-linejoin="round"/>
          <path d="M156,210 L171,210" stroke="#22f0ff" stroke-width="3.2" stroke-linecap="round"/>
          <g id="bone-ring-r" filter="url(#ag-glow)">
            <ellipse cx="164" cy="212" rx="14" ry="5" fill="none" stroke="url(#ag-cyan)" stroke-width="2.6"/>
          </g>
          <g id="bone-hand-r">
            <circle cx="165" cy="221" r="8.5" fill="#ffe1d3" stroke="#1a2146" stroke-width="2.5"/>
            <path d="M171,221 C173,227 168,230 166,226" fill="#ffe1d3" stroke="#1a2146" stroke-width="2" stroke-linecap="round"/>
          </g>
        </g>
      </g>

      <!-- NECK & HEAD BONE (pivot at neck: 120, 148) -->
      <g id="bone-neck">
        <rect x="112" y="140" width="16" height="16" rx="6" fill="#f7d3c2" stroke="#1a2146" stroke-width="2.4"/>
        <g id="bone-head">
          <!-- Floating Anti-Gravity Halo (spring physics) -->
          <g id="bone-halo" filter="url(#ag-glow)">
            <ellipse cx="120" cy="40" rx="34" ry="8.5" fill="none" stroke="url(#ag-cyan)" stroke-width="4.2"/>
            <ellipse cx="120" cy="40" rx="22" ry="4.5" fill="none" stroke="#c084fc" stroke-width="2"/>
            <circle cx="152" cy="39" r="4" fill="#ffe066" stroke="#1a2146" stroke-width="1.4"/>
          </g>

          <!-- Cute Ears -->
          <ellipse cx="73" cy="112" rx="7" ry="10" fill="#ffe1d3" stroke="#1a2146" stroke-width="2.5"/>
          <ellipse cx="167" cy="112" rx="7" ry="10" fill="#ffe1d3" stroke="#1a2146" stroke-width="2.5"/>

          <!-- Face Base -->
          <path d="M74,98 C74,66 166,66 166,98 C166,130 144,148 120,148 C96,148 74,130 74,98 Z" fill="#ffe8dc" stroke="#1a2146" stroke-width="2.9"/>

          <!-- Face Features (subtle cursor gaze shift!) -->
          <g id="bone-face">
            <!-- Blush cheeks -->
            <ellipse cx="89" cy="124" rx="11" ry="6" fill="url(#ag-blush)"/>
            <ellipse cx="151" cy="124" rx="11" ry="6" fill="url(#ag-blush)"/>

            <!-- LEFT EYE (separate blink + iris) -->
            <g id="eye-l">
              <g class="eye-open">
                <ellipse cx="98" cy="112" rx="11.5" ry="13.5" fill="#ffffff" stroke="#1a2146" stroke-width="2.4"/>
                <g id="iris-l">
                  <ellipse cx="99" cy="113" rx="8.8" ry="10.8" fill="url(#ag-iris)"/>
                  <ellipse cx="99" cy="113" rx="4.4" ry="5.6" fill="#09112b"/>
                  <path d="M99,108 L100.5,112 L104.5,113.5 L100.5,115 L99,119 L97.5,115 L93.5,113.5 L97.5,112 Z" fill="#d9fdff" opacity="0.82"/>
                  <circle cx="95" cy="107" r="3.4" fill="#ffffff"/>
                  <circle cx="103" cy="118" r="1.8" fill="#ffffff"/>
                </g>
                <path d="M85,103 C91,96 105,96 111,103" fill="none" stroke="#1a2146" stroke-width="3.8" stroke-linecap="round"/>
              </g>
              <path class="eye-closed" d="M86,113 C92,107 104,107 110,113" fill="none" stroke="#1a2146" stroke-width="3.6" stroke-linecap="round" style="display:none;"/>
              <g class="eye-panic" style="display:none;">
                <circle cx="98" cy="112" r="11" fill="#ffffff" stroke="#1a2146" stroke-width="2.4"/>
                <path d="M98,112 m-6,0 a6,6 0 1,1 12,0 a4,4 0 1,1 -8,0 a2,2 0 1,1 4,0" fill="none" stroke="#00a6ff" stroke-width="2.2" stroke-linecap="round"/>
              </g>
            </g>

            <!-- RIGHT EYE (separate blink + wink + iris) -->
            <g id="eye-r">
              <g class="eye-open">
                <ellipse cx="142" cy="112" rx="11.5" ry="13.5" fill="#ffffff" stroke="#1a2146" stroke-width="2.4"/>
                <g id="iris-r">
                  <ellipse cx="141" cy="113" rx="8.8" ry="10.8" fill="url(#ag-iris)"/>
                  <ellipse cx="141" cy="113" rx="4.4" ry="5.6" fill="#09112b"/>
                  <path d="M141,108 L142.5,112 L146.5,113.5 L142.5,115 L141,119 L139.5,115 L135.5,113.5 L139.5,112 Z" fill="#d9fdff" opacity="0.82"/>
                  <circle cx="137" cy="107" r="3.4" fill="#ffffff"/>
                  <circle cx="145" cy="118" r="1.8" fill="#ffffff"/>
                </g>
                <path d="M129,103 C135,96 149,96 155,103" fill="none" stroke="#1a2146" stroke-width="3.8" stroke-linecap="round"/>
              </g>
              <path class="eye-closed" d="M130,113 C136,107 148,107 154,113" fill="none" stroke="#1a2146" stroke-width="3.6" stroke-linecap="round" style="display:none;"/>
              <g class="eye-panic" style="display:none;">
                <circle cx="142" cy="112" r="11" fill="#ffffff" stroke="#1a2146" stroke-width="2.4"/>
                <path d="M142,112 m-6,0 a6,6 0 1,1 12,0 a4,4 0 1,1 -8,0 a2,2 0 1,1 4,0" fill="none" stroke="#00a6ff" stroke-width="2.2" stroke-linecap="round"/>
              </g>
            </g>

            <!-- Cute Nose -->
            <circle cx="120" cy="122" r="1.5" fill="#d69c87"/>

            <!-- Animated Mouth (lip-sync + moods) -->
            <g id="mouth">
              <path class="m-smile" d="M111,130 C115,137 125,137 129,130" fill="none" stroke="#8a384c" stroke-width="2.8" stroke-linecap="round"/>
              <path class="m-open" d="M111,129 Q120,143 129,129 Q120,132 111,129 Z" fill="#f06284" stroke="#7a253b" stroke-width="2" style="display:none;"/>
              <ellipse class="m-talk" cx="120" cy="133" rx="6.5" ry="4.8" fill="#f06284" stroke="#7a253b" stroke-width="2" style="display:none;"/>
              <path class="m-panic" d="M112,135 Q116,129 120,134 Q124,139 128,133" fill="none" stroke="#7a253b" stroke-width="2.5" stroke-linecap="round" style="display:none;"/>
            </g>

            <!-- Panic Sweatdrop -->
            <path id="fx-sweat" d="M161,88 C166,97 166,104 161,104 C156,104 156,97 161,88 Z" fill="#60dcff" stroke="#1a2146" stroke-width="2" style="display:none;"/>
          </g>

          <!-- Side Hair Locks (spring physics!) -->
          <g id="bone-side-hair-l">
            <path d="M84,82 C70,96 64,126 70,154 C80,144 83,124 85,104 Z" fill="url(#ag-hair)" stroke="#1a2146" stroke-width="2.6" stroke-linejoin="round"/>
          </g>
          <g id="bone-side-hair-r">
            <path d="M156,82 C170,96 176,126 170,154 C160,144 157,124 155,104 Z" fill="url(#ag-hair)" stroke="#1a2146" stroke-width="2.6" stroke-linejoin="round"/>
          </g>

          <!-- Crown Hair & Front Bangs -->
          <g id="bone-bangs">
            <path d="M68,104 C66,64 90,52 120,52 C150,52 174,64 172,104 C164,92 154,84 148,96 C142,84 134,82 128,99 C122,82 114,82 108,98 C100,83 92,84 86,98 C80,86 74,94 68,104 Z" fill="url(#ag-hair)" stroke="#1a2146" stroke-width="2.9" stroke-linejoin="round"/>
            <!-- Soft hair highlight sheen -->
            <path d="M90,72 C104,63 136,63 150,72" fill="none" stroke="#ffffff" stroke-width="4.2" stroke-linecap="round" opacity="0.8"/>
            <!-- Cosmic star hairpins -->
            <g filter="url(#ag-glow)">
              <path d="M84,80 L87,86 L93,88 L87,90 L84,96 L81,90 L75,88 L81,86 Z" fill="#22f0ff" stroke="#1a2146" stroke-width="1.6"/>
              <path d="M152,78 L154,83 L159,84 L154,86 L152,91 L150,86 L145,84 L150,83 Z" fill="#a855f7" stroke="#1a2146" stroke-width="1.5"/>
            </g>
          </g>

          <!-- Ahoge (bouncy spring cowlick!) -->
          <g id="bone-ahoge">
            <path d="M120,55 C114,38 128,28 138,34 C128,36 125,44 125,55 Z" fill="#eef4ff" stroke="#1a2146" stroke-width="2.5" stroke-linejoin="round"/>
          </g>
        </g>
      </g>
    </g>
  </g>
</svg>`;
}

function createPixelSvg() {
  return `
<svg viewBox="0 0 240 290" width="240" height="290" xmlns="${SVG_NS}" shape-rendering="crispEdges" style="overflow:visible; filter: drop-shadow(0 6px 0 rgba(16,20,42,0.45));">
  <g id="bone-root">
    <!-- Pixel Wings -->
    <g id="bone-wing-l">
      <rect x="44" y="156" width="40" height="12" fill="#22f0ff" stroke="#141838" stroke-width="3"/>
      <rect x="56" y="170" width="28" height="12" fill="#a855f7" stroke="#141838" stroke-width="3"/>
    </g>
    <g id="bone-wing-r">
      <rect x="156" y="156" width="40" height="12" fill="#22f0ff" stroke="#141838" stroke-width="3"/>
      <rect x="156" y="170" width="28" height="12" fill="#a855f7" stroke="#141838" stroke-width="3"/>
    </g>

    <!-- Back Hair -->
    <g id="bone-back-hair">
      <rect x="68" y="96" width="104" height="68" fill="#a6b6e8" stroke="#141838" stroke-width="4"/>
    </g>

    <!-- Legs & Shins -->
    <g id="bone-leg-l">
      <rect x="92" y="218" width="20" height="24" fill="#ffe1d3" stroke="#141838" stroke-width="3"/>
      <g id="bone-shin-l">
        <rect x="92" y="240" width="20" height="16" fill="#1e2450" stroke="#141838" stroke-width="3"/>
        <rect x="86" y="254" width="28" height="16" fill="#f8fafc" stroke="#141838" stroke-width="3"/>
        <rect x="88" y="262" width="24" height="5" fill="#22f0ff"/>
      </g>
    </g>
    <g id="bone-leg-r">
      <rect x="128" y="218" width="20" height="24" fill="#ffe1d3" stroke="#141838" stroke-width="3"/>
      <g id="bone-shin-r">
        <rect x="128" y="240" width="20" height="16" fill="#1e2450" stroke="#141838" stroke-width="3"/>
        <rect x="126" y="254" width="28" height="16" fill="#f8fafc" stroke="#141838" stroke-width="3"/>
        <rect x="128" y="262" width="24" height="5" fill="#22f0ff"/>
      </g>
    </g>

    <!-- Skirt -->
    <g id="bone-skirt">
      <rect x="82" y="204" width="76" height="28" fill="#1e2450" stroke="#141838" stroke-width="4"/>
      <rect x="84" y="224" width="72" height="6" fill="#22f0ff"/>
    </g>

    <!-- Torso -->
    <g id="bone-torso">
      <g id="bone-arm-l">
        <rect x="70" y="158" width="20" height="32" fill="#f8fafc" stroke="#141838" stroke-width="4"/>
        <g id="bone-forearm-l">
          <rect x="68" y="188" width="20" height="24" fill="#1e2450" stroke="#141838" stroke-width="4"/>
          <g id="bone-ring-l">
            <rect x="62" y="204" width="32" height="6" fill="#22f0ff"/>
          </g>
          <g id="bone-hand-l">
            <rect x="69" y="212" width="18" height="16" fill="#ffe1d3" stroke="#141838" stroke-width="3"/>
          </g>
        </g>
      </g>

      <!-- Hoodie -->
      <rect x="86" y="154" width="68" height="54" fill="#f8fafc" stroke="#141838" stroke-width="4"/>
      <rect x="88" y="174" width="64" height="18" fill="#1e2450"/>
      <rect x="114" y="177" width="12" height="12" fill="#22f0ff"/>
      <rect x="108" y="156" width="6" height="22" fill="#22f0ff"/>
      <rect x="126" y="156" width="6" height="22" fill="#a855f7"/>

      <g id="bone-arm-r">
        <rect x="150" y="158" width="20" height="32" fill="#f8fafc" stroke="#141838" stroke-width="4"/>
        <g id="bone-forearm-r">
          <rect x="152" y="188" width="20" height="24" fill="#1e2450" stroke="#141838" stroke-width="4"/>
          <g id="bone-ring-r">
            <rect x="146" y="204" width="32" height="6" fill="#22f0ff"/>
          </g>
          <g id="bone-hand-r">
            <rect x="153" y="212" width="18" height="16" fill="#ffe1d3" stroke="#141838" stroke-width="3"/>
          </g>
        </g>
      </g>

      <!-- Neck & Head -->
      <g id="bone-neck">
        <rect x="110" y="140" width="20" height="16" fill="#f7d3c2" stroke="#141838" stroke-width="3"/>
        <g id="bone-head">
          <!-- Pixel Halo -->
          <g id="bone-halo">
            <rect x="84" y="34" width="72" height="8" fill="#22f0ff" stroke="#141838" stroke-width="3"/>
            <rect x="96" y="36" width="48" height="4" fill="#a855f7"/>
            <rect x="152" y="30" width="10" height="10" fill="#facc15" stroke="#141838" stroke-width="2"/>
          </g>

          <!-- Face -->
          <rect x="74" y="70" width="92" height="74" fill="#ffe8dc" stroke="#141838" stroke-width="4"/>

          <g id="bone-face">
            <rect x="82" y="120" width="16" height="8" fill="#ff7fa0" opacity="0.7"/>
            <rect x="142" y="120" width="16" height="8" fill="#ff7fa0" opacity="0.7"/>

            <g id="eye-l">
              <g class="eye-open">
                <rect x="88" y="100" width="20" height="22" fill="#ffffff" stroke="#141838" stroke-width="3"/>
                <g id="iris-l">
                  <rect x="92" y="103" width="14" height="16" fill="#00b4ff"/>
                  <rect x="96" y="107" width="8" height="9" fill="#09112b"/>
                  <rect x="93" y="104" width="6" height="6" fill="#ffffff"/>
                </g>
              </g>
              <rect class="eye-closed" x="88" y="109" width="20" height="5" fill="#141838" style="display:none;"/>
              <g class="eye-panic" style="display:none;">
                <rect x="88" y="100" width="20" height="22" fill="#ffffff" stroke="#141838" stroke-width="3"/>
                <rect x="94" y="106" width="8" height="8" fill="#22f0ff"/>
              </g>
            </g>

            <g id="eye-r">
              <g class="eye-open">
                <rect x="132" y="100" width="20" height="22" fill="#ffffff" stroke="#141838" stroke-width="3"/>
                <g id="iris-r">
                  <rect x="134" y="103" width="14" height="16" fill="#00b4ff"/>
                  <rect x="136" y="107" width="8" height="9" fill="#09112b"/>
                  <rect x="135" y="104" width="6" height="6" fill="#ffffff"/>
                </g>
              </g>
              <rect class="eye-closed" x="132" y="109" width="20" height="5" fill="#141838" style="display:none;"/>
              <g class="eye-panic" style="display:none;">
                <rect x="132" y="100" width="20" height="22" fill="#ffffff" stroke="#141838" stroke-width="3"/>
                <rect x="138" y="106" width="8" height="8" fill="#22f0ff"/>
              </g>
            </g>

            <g id="mouth">
              <rect class="m-smile" x="112" y="128" width="16" height="5" fill="#8a384c"/>
              <rect class="m-open" x="112" y="126" width="16" height="12" fill="#f06284" stroke="#141838" stroke-width="2" style="display:none;"/>
              <rect class="m-talk" x="114" y="128" width="12" height="8" fill="#f06284" stroke="#141838" stroke-width="2" style="display:none;"/>
              <rect class="m-panic" x="112" y="128" width="16" height="8" fill="#7a253b" style="display:none;"/>
            </g>
            <rect id="fx-sweat" x="156" y="88" width="10" height="14" fill="#38e0ff" stroke="#141838" stroke-width="2" style="display:none;"/>
          </g>

          <!-- Side Locks -->
          <g id="bone-side-hair-l">
            <rect x="64" y="84" width="16" height="66" fill="#e5edff" stroke="#141838" stroke-width="4"/>
          </g>
          <g id="bone-side-hair-r">
            <rect x="160" y="84" width="16" height="66" fill="#e5edff" stroke="#141838" stroke-width="4"/>
          </g>

          <!-- Bangs + Pixel Hairpins -->
          <g id="bone-bangs">
            <rect x="66" y="54" width="108" height="32" fill="#f4f8ff" stroke="#141838" stroke-width="4"/>
            <rect x="76" y="82" width="22" height="16" fill="#e5edff" stroke="#141838" stroke-width="3"/>
            <rect x="108" y="82" width="24" height="14" fill="#e5edff" stroke="#141838" stroke-width="3"/>
            <rect x="142" y="82" width="22" height="16" fill="#e5edff" stroke="#141838" stroke-width="3"/>
            <rect x="76" y="76" width="12" height="12" fill="#22f0ff" stroke="#141838" stroke-width="2"/>
            <rect x="150" y="74" width="12" height="12" fill="#a855f7" stroke="#141838" stroke-width="2"/>
          </g>

          <!-- Ahoge -->
          <g id="bone-ahoge">
            <rect x="116" y="38" width="10" height="18" fill="#f4f8ff" stroke="#141838" stroke-width="3"/>
            <rect x="124" y="32" width="14" height="10" fill="#f4f8ff" stroke="#141838" stroke-width="3"/>
          </g>
        </g>
      </g>
    </g>
  </g>
</svg>`;
}

export class Rig2DController {
  constructor() {
    this.host = null;
    this.skin = null;
    this.bones = {};
    this.rafId = null;
    this.lastTime = 0;

    this.motion = "taskbar_climb";
    this.mood = "happy";
    this.bubbleSide = "right";
    this.clipTime = 0;
    this.totalTime = 0;

    this.talking = false;
    this.ptrX = 0;
    this.ptrY = 0;

    // Blink scheduler (natural 2.4s–4.8s + occasional double blink)
    this.blinkTimer = 1.8;
    this.blinkDur = 0;
    this.doubleBlinkQueued = false;

    // Secondary motion spring-damper physics (zeta ~0.48–0.65: lively, zero jello!)
    this.springs = {
      haloY: new Spring1D(150, 14, 0),
      haloRot: new Spring1D(120, 13, 0),
      ahogeRot: new Spring1D(210, 14, 0),
      backHairRot: new Spring1D(145, 16, 0),
      sideHairL: new Spring1D(170, 15, 0),
      sideHairR: new Spring1D(170, 15, 0),
      skirtRot: new Spring1D(160, 15, 0),
      wristL: new Spring1D(220, 19, 0),
      wristR: new Spring1D(220, 19, 0),
    };

    this.reactionOrder = ["wave_hello", "explain_point", "happy_celebrate", "panic_flustered"];
    this.reactionIdx = 0;
    this.overrideClip = null;
    this.overrideTimer = 0;

    this.prevRootX = 0;
    this.prevRootY = 0;
  }

  mount(containerEl, skin = "anime") {
    this.host = containerEl;
    if (this.skin !== skin || !this.host.querySelector("svg")) {
      this.skin = skin;
      this.host.innerHTML = skin === "pixel" ? createPixelSvg() : createAnimeSvg();
      const q = (sel) => this.host.querySelector(sel);
      this.bones = {
        root: q("#bone-root"),
        wingL: q("#bone-wing-l"),
        wingR: q("#bone-wing-r"),
        backHair: q("#bone-back-hair"),
        legL: q("#bone-leg-l"),
        shinL: q("#bone-shin-l"),
        legR: q("#bone-leg-r"),
        shinR: q("#bone-shin-r"),
        skirt: q("#bone-skirt"),
        torso: q("#bone-torso"),
        armL: q("#bone-arm-l"),
        forearmL: q("#bone-forearm-l"),
        ringL: q("#bone-ring-l"),
        handL: q("#bone-hand-l"),
        armR: q("#bone-arm-r"),
        forearmR: q("#bone-forearm-r"),
        ringR: q("#bone-ring-r"),
        handR: q("#bone-hand-r"),
        neck: q("#bone-neck"),
        head: q("#bone-head"),
        halo: q("#bone-halo"),
        face: q("#bone-face"),
        eyeL: q("#eye-l"),
        eyeR: q("#eye-r"),
        irisL: q("#iris-l"),
        irisR: q("#iris-r"),
        mouth: q("#mouth"),
        sweat: q("#fx-sweat"),
        sideHairL: q("#bone-side-hair-l"),
        sideHairR: q("#bone-side-hair-r"),
        bangs: q("#bone-bangs"),
        ahoge: q("#bone-ahoge"),
      };
    }
    this.startLoop();
  }

  playSequence(motion = "taskbar_climb", mood = "happy", bubbleSide = "right") {
    this.motion = motion;
    this.mood = mood;
    this.bubbleSide = bubbleSide;
    this.clipTime = 0;
    this.overrideClip = null;
    this.overrideTimer = 0;
    this.prevRootX = 0;
    this.prevRootY = 0;
    Object.values(this.springs).forEach((s) => s.reset(0));
    this.startLoop();
  }

  setTalking(isTalking) {
    this.talking = Boolean(isTalking);
  }

  setPointer(nx, ny) {
    this.ptrX = clamp(nx, -1, 1);
    this.ptrY = clamp(ny, -1, 1);
  }

  cycleReaction() {
    this.reactionIdx = (this.reactionIdx + 1) % this.reactionOrder.length;
    this.overrideClip = this.reactionOrder[this.reactionIdx];
    this.overrideTimer = 2.6;
    this.clipTime = 0;
    return this.overrideClip;
  }

  startLoop() {
    if (this.rafId !== null) return;
    this.lastTime = performance.now();
    const tick = (now) => {
      const dt = Math.min((now - this.lastTime) / 1000, 0.033);
      this.lastTime = now;
      this.update(dt);
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  stop() {
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }

  _tf(el, tx, ty, rot, px, py, sx = 1, sy = 1) {
    if (!el) return;
    el.setAttribute(
      "transform",
      `translate(${tx.toFixed(2)} ${ty.toFixed(2)}) translate(${px} ${py}) rotate(${rot.toFixed(2)}) scale(${sx.toFixed(3)} ${sy.toFixed(3)}) translate(${-px} ${-py})`
    );
  }

  _updateFace(dt, forceWink = false, forcePanic = false) {
    if (!this.bones.eyeL) return;

    // Blink scheduler
    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkDur = 0.13;
      if (this.doubleBlinkQueued) {
        this.doubleBlinkQueued = false;
        this.blinkTimer = 2.6 + Math.random() * 2.2;
      } else {
        this.doubleBlinkQueued = Math.random() < 0.24;
        this.blinkTimer = this.doubleBlinkQueued ? 0.24 : 2.4 + Math.random() * 2.4;
      }
    }
    const blinking = this.blinkDur > 0;
    if (this.blinkDur > 0) this.blinkDur -= dt;

    const setEyeState = (eyeEl, mode) => {
      if (!eyeEl) return;
      eyeEl.querySelector(".eye-open").style.display = mode === "open" ? "" : "none";
      eyeEl.querySelector(".eye-closed").style.display = mode === "closed" ? "" : "none";
      eyeEl.querySelector(".eye-panic").style.display = mode === "panic" ? "" : "none";
    };

    if (forcePanic) {
      setEyeState(this.bones.eyeL, "panic");
      setEyeState(this.bones.eyeR, "panic");
    } else if (blinking) {
      setEyeState(this.bones.eyeL, "closed");
      setEyeState(this.bones.eyeR, "closed");
    } else if (forceWink) {
      setEyeState(this.bones.eyeL, "open");
      setEyeState(this.bones.eyeR, "closed");
    } else {
      setEyeState(this.bones.eyeL, "open");
      setEyeState(this.bones.eyeR, "open");
    }

    // Subtle iris gaze tracking
    const gx = (this.ptrX * 2.8).toFixed(2);
    const gy = (this.ptrY * 2.0).toFixed(2);
    if (this.bones.irisL) this.bones.irisL.setAttribute("transform", `translate(${gx} ${gy})`);
    if (this.bones.irisR) this.bones.irisR.setAttribute("transform", `translate(${gx} ${gy})`);

    // Mouth lip-sync & mood
    const m = this.bones.mouth;
    if (m) {
      let mode = "smile";
      if (forcePanic) mode = "panic";
      else if (this.talking) mode = Math.sin(this.totalTime * 19) > 0.1 ? "open" : "talk";
      else if (this.mood === "happy" && !forcePanic) mode = "smile";

      m.querySelector(".m-smile").style.display = mode === "smile" ? "" : "none";
      m.querySelector(".m-open").style.display = mode === "open" ? "" : "none";
      m.querySelector(".m-talk").style.display = mode === "talk" ? "" : "none";
      m.querySelector(".m-panic").style.display = mode === "panic" ? "" : "none";
    }

    if (this.bones.sweat) {
      this.bones.sweat.style.display = forcePanic ? "" : "none";
    }
  }

  update(dt) {
    if (!this.bones.root) return;
    this.totalTime += dt;
    this.clipTime += dt;

    if (this.overrideTimer > 0) {
      this.overrideTimer -= dt;
      if (this.overrideTimer <= 0) {
        this.overrideClip = null;
      }
    }

    const t = this.totalTime;
    const ct = this.clipTime;
    const dir = this.bubbleSide === "right" ? 1 : -1;

    // Default neutral pose
    let rootX = 0, rootY = 0, rootRot = 0, scaleY = 1;
    let torsoRot = 0, headRot = 0;
    let armL = 12, foreL = 10, armR = -12, foreR = -10;
    let legL = 0, shinL = 0, legR = 0, shinR = 0;
    let wingFlap = 8 * Math.sin(t * 4.2);
    let forceWink = false;
    let forcePanic = this.mood === "panic";
    let gravitySign = 1;

    // Idle breathing baseline (always alive!)
    const breath = Math.sin(t * 2.3);
    const breathLag = Math.sin(t * 2.3 - 0.55); // overlapping action phase lag
    rootY += -3.5 * breath;
    torsoRot += 1.6 * Math.sin(t * 1.4);
    headRot += 3.2 * Math.sin(t * 1.4 - 0.65);

    // Choose active choreography
    const active = this.overrideClip || this.motion;

    if (active === "taskbar_climb" && !this.overrideClip && ct < 1.25) {
      // Phase 1 (0–0.44s): Peek head over taskbar while gripping rim
      // Phase 2 (0.44–0.62s): Anticipation dip
      // Phase 3 (0.62–1.05s): Hoist up with vertical stretch -> overshoot
      // Phase 4 (1.05–1.25s): Squash settle into alive stance
      if (ct < 0.44) {
        const p = smoothstep(ct / 0.24);
        rootY = lerp(220, 118, p);
        scaleY = lerp(0.95, 1.02, p);
        headRot = 9 * Math.sin(ct * 9.5); // curious peek left-right!
        armL = 112;
        foreL = 22;
        armR = -112;
        foreR = -22;
        legL = 14;
        legR = -14;
      } else if (ct < 0.62) {
        const p = smoothstep((ct - 0.44) / 0.18);
        rootY = lerp(118, 134, p); // anticipation dip!
        scaleY = lerp(1.02, 0.89, p);
        torsoRot = 5 * p;
        headRot = -6 * p;
        armL = lerp(112, 132, p);
        armR = lerp(-112, -132, p);
        foreL = 14;
        foreR = -14;
      } else if (ct < 1.02) {
        const p = easeOutBack((ct - 0.62) / 0.40, 1.55);
        rootY = lerp(134, 0, p);
        const speedStretch = Math.sin(clamp((ct - 0.62) / 0.34, 0, 1) * Math.PI);
        scaleY = 1 + 0.13 * speedStretch;
        armL = lerp(132, 22, smoothstep((ct - 0.62) / 0.36));
        armR = lerp(-132, -22, smoothstep((ct - 0.62) / 0.36));
        foreL = lerp(14, 18, p);
        foreR = lerp(-14, -18, p);
        legL = 18 * speedStretch;
        legR = -14 * speedStretch;
        wingFlap = 22 * speedStretch;
      } else {
        const p = smoothstep((ct - 1.02) / 0.23);
        const squash = Math.sin(p * Math.PI);
        scaleY = 1 - 0.10 * squash; // squash settle!
        rootY = 4 * squash;
        armL = 18 + 10 * squash;
        armR = -18 - 10 * squash;
      }
    } else if (active === "taskbar_pop" && !this.overrideClip && ct < 0.82) {
      if (ct < 0.16) {
        // Anticipation crouch off-edge
        rootY = 235;
        scaleY = 0.86;
      } else if (ct < 0.56) {
        const p = (ct - 0.16) / 0.40;
        const arc = easeOutBack(p, 1.85);
        rootY = lerp(235, 0, arc);
        scaleY = 1 + 0.18 * Math.sin(clamp(p, 0, 1) * Math.PI);
        armL = lerp(120, 150, Math.sin(p * Math.PI));
        armR = -lerp(120, 150, Math.sin(p * Math.PI));
        legL = 22 * Math.sin(p * Math.PI);
        legR = -22 * Math.sin(p * Math.PI);
        wingFlap = 26 * Math.sin(p * Math.PI);
      } else {
        const p = (ct - 0.56) / 0.26;
        const sq = Math.sin(clamp(p, 0, 1) * Math.PI);
        scaleY = 1 - 0.13 * sq;
        rootY = 6 * sq;
      }
    } else if (active === "edge_peek_left" || active === "edge_peek_right") {
      const sgn = active === "edge_peek_left" ? 1 : -1;
      const enterP = easeOutBack(clamp(ct / 0.65, 0, 1), 1.35);
      rootX = lerp(-sgn * 115, -sgn * 14, enterP);
      torsoRot = sgn * (9 + 2.5 * Math.sin(t * 2.2));
      headRot = sgn * (7 + 3.5 * Math.sin(t * 2.2 - 0.6));
      if (sgn === 1) {
        // Left edge gripped by left arm; right arm waves cheerfully!
        armL = 48;
        foreL = 28;
        armR = -126 + 22 * Math.sin(t * 6.0);
        foreR = -28 + 26 * Math.sin(t * 6.0 - 0.55); // overlapping wave lag!
      } else {
        armR = -48;
        foreR = -28;
        armL = 126 - 22 * Math.sin(t * 6.0);
        foreL = 28 - 26 * Math.sin(t * 6.0 - 0.55);
      }
      legL = -sgn * 8 + 5 * Math.sin(t * 2.6);
      legR = -sgn * 8 - 5 * Math.sin(t * 2.6);
      forceWink = Math.sin(t * 1.3) > 0.65 && !forcePanic;
    } else if (active === "corner_bottom_left" || active === "corner_bottom_right") {
      const sgn = active === "corner_bottom_left" ? 1 : -1;
      torsoRot = sgn * 7 + 2 * Math.sin(t * 2.4);
      headRot = sgn * 4 + 3 * Math.sin(t * 2.4 - 0.5);
      if (sgn === 1) {
        armR = -115 + 16 * Math.sin(t * 5.2);
        foreR = -22 + 22 * Math.sin(t * 5.2 - 0.55);
        armL = 32;
      } else {
        armL = 115 - 16 * Math.sin(t * 5.2);
        foreL = 22 - 22 * Math.sin(t * 5.2 - 0.55);
        armR = -32;
      }
      wingFlap = 12 * Math.sin(t * 4.5);
    } else if (active === "edge_hang_top") {
      // Upside-down hang — gravity pulls hair & ahoge downward relative to head!
      gravitySign = -1;
      rootRot = 4.5 * Math.sin(t * 1.8);
      headRot = 4 * Math.sin(t * 1.8 - 0.6);
      armL = 135 + 10 * Math.sin(t * 2.8);
      armR = -135 - 10 * Math.sin(t * 2.8);
      legL = 12 * Math.sin(t * 2.6);
      legR = -12 * Math.sin(t * 2.6);
      forceWink = Math.sin(t * 1.5) > 0.55 && !forcePanic;
    } else if (active === "panic_flustered" || forcePanic) {
      forcePanic = true;
      rootX = 4.2 * Math.sin(t * 26);
      rootY = -4 * Math.abs(Math.sin(t * 12));
      torsoRot = 5 * Math.sin(t * 18);
      headRot = 6 * Math.sin(t * 22 - 0.5);
      armL = 118 + 20 * Math.sin(t * 20);
      foreL = 42 + 18 * Math.sin(t * 20 - 0.6);
      armR = -118 - 20 * Math.sin(t * 20);
      foreR = -42 - 18 * Math.sin(t * 20 - 0.6);
      legL = 10 * Math.sin(t * 16);
      legR = -10 * Math.sin(t * 16);
      wingFlap = 22 * Math.sin(t * 22);
    } else if (active === "happy_celebrate") {
      const cyc = (t * 1.65) % 1;
      if (cyc < 0.22) {
        // Anticipation crouch
        const p = smoothstep(cyc / 0.22);
        rootY = 9 * p;
        scaleY = 1 - 0.11 * p;
        armL = 35;
        armR = -35;
      } else if (cyc < 0.72) {
        const p = (cyc - 0.22) / 0.50;
        const hop = Math.sin(p * Math.PI);
        rootY = -22 * hop;
        scaleY = 1 + 0.10 * hop;
        armL = 35 + 115 * hop;
        armR = -35 - 115 * hop;
        foreL = 18;
        foreR = -18;
        legL = 18 * hop;
        legR = -14 * hop;
        wingFlap = 24 * hop;
      } else {
        const p = (cyc - 0.72) / 0.28;
        const sq = Math.sin(p * Math.PI);
        scaleY = 1 - 0.08 * sq;
        rootY = 4 * sq;
      }
      forceWink = cyc > 0.25 && cyc < 0.65;
    } else if (active === "wave_hello") {
      const wave = Math.sin(t * 6.8);
      const waveLag = Math.sin(t * 6.8 - 0.55);
      headRot += 6 * Math.sin(t * 3.4);
      if (dir === 1) {
        armR = -132 + 18 * wave;
        foreR = -20 + 28 * waveLag;
        armL = 22 + 6 * breathLag;
      } else {
        armL = 132 - 18 * wave;
        foreL = 20 - 28 * waveLag;
        armR = -22 - 6 * breathLag;
      }
      legL = 6 * Math.sin(t * 3.4);
      legR = -6 * Math.sin(t * 3.4);
      forceWink = Math.sin(t * 1.9) > 0.4;
    } else {
      // Default alive 'explain_point' gesture directed toward speech bubble!
      const gesture = Math.sin(t * 3.2);
      const gestureLag = Math.sin(t * 3.2 - 0.5);
      torsoRot += dir * 4.5 + 1.5 * gesture;
      headRot += dir * 3 + 3.5 * Math.sin(t * 3.2 - 0.7);
      if (dir === 1) {
        armR = -88 + 18 * gesture;
        foreR = -32 + 18 * gestureLag;
        armL = 24 + 8 * breathLag;
        foreL = 16;
      } else {
        armL = 88 - 18 * gesture;
        foreL = 32 - 18 * gestureLag;
        armR = -24 - 8 * breathLag;
        foreR = -16;
      }
      legL = 4 * breath;
      legR = -4 * breath;
    }

    // Derive instantaneous velocity for authentic physics inertia / follow-through
    const safeDt = Math.max(dt, 0.008);
    const vx = clamp((rootX - this.prevRootX) / safeDt, -500, 500);
    const vy = clamp((rootY - this.prevRootY) / safeDt, -500, 500);
    this.prevRootX = rootX;
    this.prevRootY = rootY;

    // Step 2nd-order spring-damper physics for secondary bones
    const spHaloY = this.springs.haloY.step(-vy * 0.025 + Math.sin(t * 2.8) * 3.2, dt);
    const spHaloRot = this.springs.haloRot.step(clamp(-vx * 0.04, -14, 14) + Math.sin(t * 1.9) * 3, dt);
    const spAhoge = this.springs.ahogeRot.step(
      clamp(-vx * 0.06 - headRot * 0.5, -24, 24) + (gravitySign < 0 ? 22 : 0) + Math.sin(t * 3.1) * 4,
      dt
    );
    const spBackHair = this.springs.backHairRot.step(
      clamp(-vx * 0.03 - torsoRot * 0.35, -14, 14) + Math.sin(t * 2.2 - 0.8) * 2.5,
      dt
    );
    const spSideL = this.springs.sideHairL.step(
      clamp(-vx * 0.045 - headRot * 0.45, -16, 16) + Math.max(-6, vy * 0.015) * gravitySign,
      dt
    );
    const spSideR = this.springs.sideHairR.step(
      clamp(-vx * 0.045 - headRot * 0.45, -16, 16) - Math.max(-6, vy * 0.015) * gravitySign,
      dt
    );
    const spSkirt = this.springs.skirtRot.step(
      clamp(-vx * 0.035 - torsoRot * 0.4, -12, 12) + Math.sin(t * 2.3 - 0.7) * 2,
      dt
    );
    const spWristL = this.springs.wristL.step(foreL * 0.28, dt);
    const spWristR = this.springs.wristR.step(foreR * 0.28, dt);

    // Volume-preserving squash & stretch!
    const safeSy = clamp(scaleY, 0.78, 1.24);
    const safeSx = 1 / Math.sqrt(safeSy);

    // Apply FK bone transforms with exact joint pivots
    this._tf(this.bones.root, rootX, rootY, rootRot, 120, 272, safeSx, safeSy);
    this._tf(this.bones.wingL, 0, 0, wingFlap, 96, 180);
    this._tf(this.bones.wingR, 0, 0, -wingFlap, 144, 180);
    this._tf(this.bones.backHair, 0, 0, spBackHair, 120, 96);

    this._tf(this.bones.legL, 0, 0, legL, 105, 220);
    this._tf(this.bones.shinL, 0, 0, shinL, 105, 240);
    this._tf(this.bones.legR, 0, 0, legR, 135, 220);
    this._tf(this.bones.shinR, 0, 0, shinR, 135, 240);
    this._tf(this.bones.skirt, 0, 0, spSkirt, 120, 204);

    // Breathing subtly expands torso slightly
    this._tf(this.bones.torso, 0, -1.5 * breath, torsoRot, 120, 205, 1 + 0.012 * breath, 1 + 0.015 * breath);

    // Arms -> Forearms -> Hands + glowing wrist rings
    this._tf(this.bones.armL, 0, 0, armL, 86, 166);
    this._tf(this.bones.forearmL, 0, 0, foreL, 80, 192);
    this._tf(this.bones.ringL, 0, 2 * Math.sin(t * 4), -spWristL * 0.4, 76, 212);
    this._tf(this.bones.handL, 0, 0, spWristL, 75, 214);

    this._tf(this.bones.armR, 0, 0, armR, 154, 166);
    this._tf(this.bones.forearmR, 0, 0, foreR, 160, 192);
    this._tf(this.bones.ringR, 0, -2 * Math.sin(t * 4), -spWristR * 0.4, 164, 212);
    this._tf(this.bones.handR, 0, 0, spWristR, 165, 214);

    // Head + secondary hair/halo
    this._tf(this.bones.head, 0, -1.2 * breathLag, headRot, 120, 148);
    this._tf(this.bones.halo, 0, spHaloY, spHaloRot, 120, 40);
    this._tf(this.bones.sideHairL, 0, 0, spSideL, 80, 88);
    this._tf(this.bones.sideHairR, 0, 0, spSideR, 160, 88);
    this._tf(this.bones.ahoge, 0, 0, spAhoge, 122, 54);

    this._updateFace(dt, forceWink, forcePanic);
  }
}

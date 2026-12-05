/* The War Council: original cartoon mascots (hand-drawn SVG, no game artwork).
   Owl = Scout, Fox = Tactician, Raven = Critic, Beaver = Economist (builder), Lion = Chief.
   Each has blinking eyes and an idle bob; .talking / .thinking / .done states are styled in game.css. */
(function () {
  const INK = '#20140a';
  const eyes = (lx, rx, y, r = 7, iris = INK, glint = true) => `
    <g class="eye"><circle cx="${lx}" cy="${y}" r="${r}" fill="#fff" stroke="${INK}" stroke-width="2.5"/>
      <circle cx="${lx + 1.5}" cy="${y + 1}" r="${r * .5}" fill="${iris}"/>${glint ? `<circle cx="${lx + 3}" cy="${y - 1.5}" r="1.6" fill="#fff"/>` : ''}</g>
    <g class="eye"><circle cx="${rx}" cy="${y}" r="${r}" fill="#fff" stroke="${INK}" stroke-width="2.5"/>
      <circle cx="${rx + 1.5}" cy="${y + 1}" r="${r * .5}" fill="${iris}"/>${glint ? `<circle cx="${rx + 3}" cy="${y - 1.5}" r="1.6" fill="#fff"/>` : ''}</g>`;
  const S = 'stroke="' + INK + '" stroke-width="3" stroke-linejoin="round"';

  const ART = {
    // Owl scout with a brass spyglass
    scout: `
      <ellipse cx="50" cy="96" rx="26" ry="4" fill="rgba(0,0,0,.25)"/>
      <g class="bob">
        <path d="M24 34 L30 16 L40 30 Z M76 34 L70 16 L60 30 Z" fill="#7a4e2a" ${S}/>
        <ellipse cx="50" cy="58" rx="30" ry="34" fill="#9b6a3c" ${S}/>
        <ellipse cx="50" cy="70" rx="18" ry="20" fill="#e9cf9f" ${S}/>
        <path d="M38 64 q4 4 8 0 M50 72 q4 4 8 0 M42 80 q4 4 8 0" fill="none" stroke="#b48a52" stroke-width="2.5"/>
        <circle cx="38" cy="44" r="12" fill="#f3e3c0" ${S}/><circle cx="62" cy="44" r="12" fill="#f3e3c0" ${S}/>
        ${eyes(38, 62, 44, 7.5, '#2a6f97')}
        <path d="M46 54 L50 62 L54 54 Z" fill="#f2a92c" ${S}/>
        <g transform="rotate(-28 78 66)"><rect x="66" y="60" width="26" height="10" rx="3" fill="#d8a237" ${S}/>
          <rect x="88" y="58" width="7" height="14" rx="2" fill="#b07a1c" ${S}/></g>
      </g>`,
    // Fox tactician with a red war bandana
    tactician: `
      <ellipse cx="50" cy="96" rx="26" ry="4" fill="rgba(0,0,0,.25)"/>
      <g class="bob">
        <path d="M22 40 L26 10 L44 30 Z M78 40 L74 10 L56 30 Z" fill="#ef7d2b" ${S}/>
        <path d="M28 34 L30 18 L39 30 Z M72 34 L70 18 L61 30 Z" fill="#3a2414"/>
        <path d="M18 46 Q50 18 82 46 Q86 78 50 92 Q14 78 18 46 Z" fill="#ef7d2b" ${S}/>
        <path d="M24 60 Q36 66 50 86 Q64 66 76 60 Q72 82 50 92 Q28 82 24 60 Z" fill="#fff4e3" ${S}/>
        <path d="M20 40 Q50 26 80 40 L80 48 Q50 36 20 48 Z" fill="#d7362b" ${S}/>
        <path d="M80 44 l12 -6 l-4 10 Z" fill="#d7362b" ${S}/>
        ${eyes(38, 62, 56, 6.5, '#3b7d2b')}
        <path d="M33 49 l10 3 M67 49 l-10 3" stroke="${INK}" stroke-width="3" stroke-linecap="round"/>
        <ellipse cx="50" cy="72" rx="5" ry="3.6" fill="${INK}"/>
        <path d="M44 79 q6 5 12 0" fill="none" stroke="${INK}" stroke-width="2.5" stroke-linecap="round"/>
      </g>`,
    // Raven critic with a gold monocle
    critic: `
      <ellipse cx="50" cy="96" rx="26" ry="4" fill="rgba(0,0,0,.25)"/>
      <g class="bob">
        <path d="M40 18 q6 -12 12 -2 q6 -10 10 4" fill="#2d3550" ${S}/>
        <ellipse cx="50" cy="58" rx="30" ry="34" fill="#2d3550" ${S}/>
        <path d="M20 62 Q10 74 24 86 Q30 74 26 62 Z M80 62 Q90 74 76 86 Q70 74 74 62 Z" fill="#232a40" ${S}/>
        ${eyes(38, 62, 46, 7, '#7a2e8f')}
        <circle cx="62" cy="46" r="11" fill="none" stroke="#e8b22e" stroke-width="3.5"/>
        <path d="M71 53 Q76 66 72 78" fill="none" stroke="#e8b22e" stroke-width="2"/>
        <path d="M33 37 l11 2 M57 36 l12 -2" stroke="${INK}" stroke-width="3.5" stroke-linecap="round"/>
        <path d="M42 56 L50 72 L58 56 Q50 52 42 56 Z" fill="#f2a92c" ${S}/>
        <ellipse cx="50" cy="80" rx="13" ry="8" fill="#3f4a6e"/>
      </g>`,
    // Beaver economist in a builder's hard hat
    economist: `
      <ellipse cx="50" cy="96" rx="26" ry="4" fill="rgba(0,0,0,.25)"/>
      <g class="bob">
        <circle cx="24" cy="36" r="8" fill="#8a5a33" ${S}/><circle cx="76" cy="36" r="8" fill="#8a5a33" ${S}/>
        <ellipse cx="50" cy="60" rx="31" ry="32" fill="#a8703f" ${S}/>
        <ellipse cx="50" cy="70" rx="17" ry="13" fill="#e9cf9f" ${S}/>
        <path d="M22 34 Q50 4 78 34 Z" fill="#ffc627" ${S}/><rect x="18" y="32" width="64" height="7" rx="3" fill="#f0a500" ${S}/>
        <rect x="46" y="14" width="8" height="18" rx="3" fill="#ffd95a" stroke="${INK}" stroke-width="2"/>
        ${eyes(39, 61, 50, 6.5, INK)}
        <ellipse cx="50" cy="62" rx="5.5" ry="4" fill="${INK}"/>
        <rect x="44" y="70" width="12" height="11" rx="2" fill="#fff" ${S}/><path d="M50 70 v11" stroke="${INK}" stroke-width="2"/>
      </g>`,
    // Lion chief with a crown
    chief: `
      <ellipse cx="50" cy="96" rx="28" ry="4" fill="rgba(0,0,0,.25)"/>
      <g class="bob">
        <path d="M50 10 L62 16 L74 12 L80 24 L92 30 L88 44 L96 56 L86 66 L88 80 L74 84 L66 96 L50 90 L34 96 L26 84 L12 80 L14 66 L4 56 L12 44 L8 30 L20 24 L26 12 L38 16 Z" fill="#c8641f" ${S}/>
        <circle cx="50" cy="56" r="27" fill="#f2b33d" ${S}/>
        <path d="M34 22 L38 8 L45 18 L50 4 L55 18 L62 8 L66 22 Z" fill="#ffd23f" ${S}/>
        <circle cx="50" cy="12" r="2.6" fill="#e2482d"/>
        ${eyes(40, 60, 52, 6.5, '#8a4b10')}
        <path d="M34 42 q6 -4 11 -1 M66 42 q-6 -4 -11 -1" fill="none" stroke="${INK}" stroke-width="3" stroke-linecap="round"/>
        <ellipse cx="50" cy="69" rx="11" ry="9" fill="#fff1cc" ${S}/>
        <path d="M45 64 L55 64 L50 70 Z" fill="${INK}"/>
        <path d="M44 74 q6 4 12 0" fill="none" stroke="${INK}" stroke-width="2.5" stroke-linecap="round"/>
      </g>`,
  };
  const NAMES = { scout: 'Hoot the Scout', tactician: 'Rook the Tactician', critic: 'Quill the Critic',
    economist: 'Bea the Economist', chief: 'Leo the Chief' };
  const AGENT_KEY = { Scout: 'scout', 'Battle Tactician': 'tactician', Critic: 'critic', 'Chief Reviewer': 'chief', Memory: 'scout', Economist: 'economist' };

  function mascot(kind, size = 64, extra = '') {
    return `<span class="mascot ${extra}" data-m="${kind}" style="width:${size}px;height:${size}px" title="${NAMES[kind] || ''}">
      <svg viewBox="0 0 100 100" width="${size}" height="${size}" aria-hidden="true">${ART[kind] || ART.chief}</svg>
      <i class="dots"><b></b><b></b><b></b></i></span>`;
  }
  window.WR_MASCOT = mascot; window.WR_MASCOT_NAMES = NAMES; window.WR_AGENT_KEY = AGENT_KEY;
})();

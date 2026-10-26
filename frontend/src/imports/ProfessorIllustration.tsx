// SVG Vector Illustration for Auth Screens (Login / Signup)
export function ProfessorIllustration() {
  return (
    <svg viewBox="0 0 340 380" xmlns="http://www.w3.org/2000/svg" className="w-full max-w-xs">
      <ellipse cx="170" cy="345" rx="130" ry="16" fill="rgba(79,70,229,0.15)" />

      {/* Desk */}
      <rect x="40" y="270" width="260" height="12" rx="4" fill="#1e2050" />
      <rect x="62" y="282" width="10" height="55" rx="3" fill="#16184a" />
      <rect x="268" y="282" width="10" height="55" rx="3" fill="#16184a" />

      {/* Monitor */}
      <rect x="132" y="182" width="108" height="78" rx="6" fill="#0f1035" stroke="#2d3180" strokeWidth="1.5" />
      <rect x="138" y="188" width="96" height="66" rx="4" fill="#060818" />
      {/* Screen glow */}
      <rect x="138" y="188" width="96" height="66" rx="4" fill="rgba(79,70,229,0.07)" />
      {/* Code lines on screen */}
      {[0, 1, 2, 3, 4].map((i) => (
        <rect key={i} x="144" y={196 + i * 11} width={i % 3 === 0 ? 58 : i % 3 === 1 ? 40 : 50} height="5" rx="2"
          fill={i === 1 ? "#4F46E5" : i === 3 ? "#10B981" : "#1e2050"} opacity="0.9" />
      ))}
      {/* Monitor stand */}
      <rect x="179" y="260" width="12" height="10" rx="2" fill="#1e2050" />
      <rect x="165" y="270" width="40" height="4" rx="2" fill="#1e2050" />

      {/* Laptop */}
      <rect x="54" y="236" width="76" height="46" rx="5" fill="#0f1035" stroke="#1e2050" strokeWidth="1.5" />
      <rect x="58" y="240" width="68" height="38" rx="3" fill="#060818" />
      {/* Laptop screen glow */}
      <rect x="58" y="240" width="68" height="38" rx="3" fill="rgba(79,70,229,0.1)" />
      {[0, 1, 2].map((i) => (
        <rect key={i} x="63" y={246 + i * 9} width={i === 1 ? 38 : 52} height="5" rx="2" fill="#4F46E5" opacity={0.5 + i * 0.1} />
      ))}
      <rect x="50" y="282" width="84" height="5" rx="2" fill="#1a1c4e" />

      {/* Books */}
      <rect x="246" y="250" width="44" height="10" rx="2" fill="#4F46E5" />
      <rect x="250" y="240" width="40" height="10" rx="2" fill="#7C3AED" />
      <rect x="248" y="230" width="42" height="10" rx="2" fill="#6366F1" />

      {/* Coffee mug */}
      <rect x="248" y="257" width="22" height="14" rx="3" fill="#1e2050" stroke="#2d3180" strokeWidth="1" />
      <path d="M270 262 Q278 261 278 268 Q278 274 270 273" fill="none" stroke="#2d3180" strokeWidth="1.5" />
      <path d="M254 255 Q255 250 253 246" fill="none" stroke="#94A3B8" strokeWidth="1" opacity="0.5" />
      <path d="M259 254 Q260 249 258 245" fill="none" stroke="#94A3B8" strokeWidth="1" opacity="0.5" />

      {/* Plant */}
      <rect x="42" y="255" width="20" height="16" rx="2" fill="#1e2050" />
      <path d="M52 255 Q44 240 47 228 Q52 218 57 228 Q60 240 52 255" fill="#15803d" />
      <path d="M52 249 Q38 236 40 222" fill="none" stroke="#15803d" strokeWidth="3" strokeLinecap="round" />
      <path d="M52 245 Q66 234 63 221" fill="none" stroke="#15803d" strokeWidth="3" strokeLinecap="round" />

      {/* Chair */}
      <rect x="128" y="308" width="84" height="8" rx="4" fill="#16184a" />
      <rect x="144" y="316" width="52" height="46" rx="3" fill="#16184a" />
      <rect x="128" y="316" width="84" height="8" rx="2" fill="#1a1c4e" />

      {/* Legs */}
      <rect x="145" y="338" width="17" height="26" rx="4" fill="#1a237e" />
      <rect x="178" y="338" width="17" height="26" rx="4" fill="#1a237e" />
      <ellipse cx="153" cy="364" rx="14" ry="5" fill="#0f1035" />
      <ellipse cx="186" cy="364" rx="14" ry="5" fill="#0f1035" />

      {/* Torso */}
      <rect x="138" y="270" width="64" height="70" rx="10" fill="#1e3a8a" />
      <path d="M170 276 L159 292 L170 287 L181 292 Z" fill="#f1f5f9" />
      <path d="M170 287 L165 318 L170 316 L175 318 Z" fill="#4F46E5" />
      <rect x="152" y="296" width="13" height="11" rx="2" fill="rgba(255,255,255,0.07)" stroke="#2d4faa" strokeWidth="1" />

      {/* Arms */}
      <rect x="108" y="276" width="32" height="14" rx="7" fill="#1e3a8a" />
      <rect x="200" y="276" width="32" height="14" rx="7" fill="#1e3a8a" />
      <ellipse cx="112" cy="284" rx="10" ry="8" fill="#c8a882" />
      <ellipse cx="228" cy="282" rx="10" ry="8" fill="#c8a882" />

      {/* Neck */}
      <rect x="159" y="258" width="22" height="16" rx="6" fill="#c8a882" />

      {/* Head */}
      <ellipse cx="170" cy="238" rx="30" ry="32" fill="#c8a882" />

      {/* Hair */}
      <ellipse cx="170" cy="210" rx="30" ry="13" fill="#1a1a2e" />
      <ellipse cx="142" cy="224" rx="9" ry="17" fill="#1a1a2e" />
      <ellipse cx="198" cy="224" rx="9" ry="17" fill="#1a1a2e" />

      {/* Glasses */}
      <rect x="149" y="236" width="18" height="11" rx="5" fill="none" stroke="#94A3B8" strokeWidth="1.5" />
      <rect x="173" y="236" width="18" height="11" rx="5" fill="none" stroke="#94A3B8" strokeWidth="1.5" />
      <line x1="167" y1="241" x2="173" y2="241" stroke="#94A3B8" strokeWidth="1.5" />
      <line x1="149" y1="241" x2="143" y2="239" stroke="#94A3B8" strokeWidth="1.5" />
      <line x1="191" y1="241" x2="197" y2="239" stroke="#94A3B8" strokeWidth="1.5" />

      {/* Eyes */}
      <ellipse cx="158" cy="241" rx="4" ry="3.5" fill="#1a1a2e" />
      <ellipse cx="182" cy="241" rx="4" ry="3.5" fill="#1a1a2e" />
      <ellipse cx="159.5" cy="239.5" rx="1.5" ry="1.5" fill="#ffffff" opacity="0.8" />
      <ellipse cx="183.5" cy="239.5" rx="1.5" ry="1.5" fill="#ffffff" opacity="0.8" />

      {/* Smile */}
      <path d="M163 253 Q170 259 177 253" fill="none" stroke="#a07850" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

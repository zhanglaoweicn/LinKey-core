export default function StudyIllustration() {
  return <svg className="lk-art" viewBox="0 0 300 185" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="lk-pages" x2="0" y2="1"><stop stopColor="#fffef7"/><stop offset="1" stopColor="#e0eee5"/></linearGradient>
      <linearGradient id="lk-sun" x2=".4" y2="1"><stop stopColor="#ffdf91"/><stop offset="1" stopColor="#f58c51"/></linearGradient>
    </defs>
    <ellipse cx="152" cy="163" rx="112" ry="12" fill="#08222e" opacity=".25"/>
    <path d="M35 110Q72 1 230 53T176 152" stroke="#bce6db" strokeDasharray="4 6" opacity=".65"/>
    <g transform="rotate(-14 201 55)">
      <circle cx="201" cy="55" r="30" fill="url(#lk-sun)"/>
      <path d="M170 49C117 51 127 72 204 68S283 46 232 48" stroke="#ffeac4" strokeWidth="4" strokeLinecap="round"/>
      <path d="M180 38Q193 30 206 33M215 73l8-4" stroke="#fff4cd" strokeWidth="3" strokeLinecap="round"/>
    </g>
    <g transform="rotate(-12 95 74)">
      <path d="M59 92L99 26L132 92Z M99 26V92M89 92V82H99" stroke="#71ddbc" strokeWidth="2" strokeLinejoin="round"/>
      {[[59,92],[99,26],[132,92]].map(([x,y])=><circle key={x} cx={x} cy={y} r="4" fill="#9cf0d1"/>)}
    </g>
    <g fill="#ffe3a2">{[[38,55],[148,49],[252,94],[265,31]].map(([x,y])=><path key={x} transform={'translate('+x+' '+y+')'} d="M0 -7Q1 -1 6 0Q1 1 0 7Q-1 1 -6 0Q-1 -1 0 -7"/>)}</g>
    <path d="M40 103Q98 87 147 112Q200 87 255 103L273 152Q203 145 152 169Q94 144 22 152Z" fill="#59c6b2" stroke="#8addc6" strokeWidth="3" strokeLinejoin="round"/>
    <path d="M46 102Q92 85 147 111Q203 83 249 102L266 145Q203 137 150 161Q96 137 30 145Z" fill="#adc9c8"/>
    <path d="M53 89Q109 80 147 111L150 157Q101 128 36 139Z" fill="url(#lk-pages)"/>
    <path d="M147 111Q194 77 244 89L260 138Q201 126 150 157Z" fill="#fffdf1"/>
    <path d="M147 111L150 157M64 103Q101 99 130 116M60 113Q97 109 129 126M57 123Q89 119 107 126M170 114Q198 99 231 102M170 124Q201 109 234 112" stroke="#acc8c9" strokeWidth="2" strokeLinecap="round"/>
    <path d="M204 117l14-1 9 38-10-5-7 8Z" fill="#fa8856"/>
  </svg>;
}

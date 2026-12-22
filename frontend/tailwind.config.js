/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // shadcn-style semantic roles. Existing game utilities share these scales.
        background: '#0b0d10',
        foreground: '#f5f7fa',
        card: '#14171c',
        border: '#2a2e36',
        primary: { DEFAULT: '#8ce9cd', foreground: '#09221d' },
        muted: { DEFAULT: '#20242b', foreground: '#aab2bf' },
        ring: '#8ce9cd',
        parchment: {
          50: '#ffffff',
          100: '#f5f7fa',
          200: '#e6eaf0',
          300: '#cbd1db',
          400: '#aab2bf',
          500: '#929ba9',
          600: '#424956',
          700: '#2a2e36',
          800: '#14171c',
          900: '#0b0d10',
          950: '#07090b',
        },
        blood: {
          100: '#ffe4e6',
          200: '#fecdd3',
          300: '#fda4af',
          400: '#fb8192',
          500: '#ef596d',
          600: '#c03850',
          700: '#982b44',
          800: '#691e31',
          900: '#461829',
          950: '#290d19',
        },
        arcane: {
          100: '#e0e7ff',
          200: '#c7d2fe',
          300: '#a5b4fc',
          400: '#9cafff',
          500: '#7588e5',
          600: '#515fbb',
          700: '#364583',
          800: '#232e54',
          900: '#171f38',
          950: '#101629',
        },
        leaf: {
          100: '#d1fae5',
          200: '#a7f3d0',
          300: '#6ee7b7',
          400: '#50dfa2',
          500: '#30bb85',
          600: '#19885c',
          700: '#156549',
          800: '#114637',
          900: '#0e3126',
        },
        gold: {
          100: '#d6fff4',
          200: '#b4f7e5',
          300: '#a1efda',
          400: '#8ce9cd',
          500: '#56cfaf',
          600: '#2c967f',
          700: '#196554',
          800: '#113e35',
          900: '#0e2b26',
        },
      },
      fontFamily: {
        fantasy: ['"Geist Variable"', 'system-ui', 'sans-serif'],
        body: ['"Geist Variable"', 'system-ui', 'sans-serif'],
      },
      keyframes: {
        'fade-in': {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        'slide-up': {
          '0%': { opacity: '0', transform: 'translateY(12px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'slide-in-right': {
          '0%': { opacity: '0', transform: 'translateX(24px)' },
          '100%': { opacity: '1', transform: 'translateX(0)' },
        },
        'scale-in': {
          '0%': { opacity: '0', transform: 'scale(0.95)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        'overlay-in': {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        'glow-pulse': {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.4' },
        },
        // HP-bar shake — plays once when a damage card mounts (UI polish).
        shake: {
          '0%, 100%': { transform: 'translateX(0)' },
          '15%': { transform: 'translateX(-3px)' },
          '30%': { transform: 'translateX(3px)' },
          '45%': { transform: 'translateX(-2px)' },
          '60%': { transform: 'translateX(2px)' },
          '75%': { transform: 'translateX(-1px)' },
        },
        // Collapsed-card expand/collapse chevron nudge.
        'chevron-down': {
          '0%, 100%': { transform: 'translateY(0)' },
          '50%': { transform: 'translateY(1px)' },
        },
      },
      animation: {
        'fade-in': 'fade-in 0.4s ease-out',
        'slide-up': 'slide-up 0.4s ease-out both',
        'slide-in-right': 'slide-in-right 0.3s ease-out both',
        'scale-in': 'scale-in 0.25s ease-out both',
        'overlay-in': 'overlay-in 0.2s ease-out',
        'glow-pulse': 'glow-pulse 2s ease-in-out infinite',
        // One-shot feedback animations (respect prefers-reduced-motion via index.css).
        shake: 'shake 0.45s ease-in-out both',
        'chevron-down': 'chevron-down 0.4s ease-in-out',
      },
    },
  },
  plugins: [],
}

const primary = '#233B50';
const paper = '#F7F6F2';
const ink = '#20252B';
const rule = '#DDDCD6';
const navy = {
  50: '#EFF3F6', 100: '#E0E8EE', 200: '#C7D4DE', 300: '#9EB3C3', 400: '#708DA4',
  500: '#456B87', 600: '#325470', 700: primary, 800: '#192E40', 900: primary, 950: '#122330',
};
const stone = {
  50: paper, 100: '#F0EFEB', 200: rule, 300: '#C6C7C5', 400: '#696F74',
  500: '#5D656C', 600: '#505A62', 700: '#39424B', 800: '#2A323A', 900: ink,
};

/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        paper, ink, rule, primary, navy, bronze: '#B49B78', caution: '#B45309',
        // Use a darker bronze for small text on paper. Keep existing utility
        // names as aliases so older views share the same neutral palette.
        clay: '#745D3C', pine: primary, teal: navy, slate: stone, charcoal: stone,
      },
      borderRadius: { '3xl': '.5rem', '2xl': '.4rem', xl: '.35rem', lg: '.3rem' },
      boxShadow: {
        xs: 'none', '2xs': 'none', sm: 'none', md: '0 2px 6px #20252b0a',
        lg: '0 4px 12px #20252b0f', xl: '0 8px 24px #20252b14', '2xl': '0 8px 24px #20252b14',
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', 'system-ui', 'sans-serif'],
        display: ['"Instrument Serif"', 'Georgia', 'serif'],
        mono: ['"IBM Plex Mono"', 'monospace'],
      },
    },
  },
  plugins: [],
}

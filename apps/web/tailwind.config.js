/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    './src/pages/**/*.{js,ts,jsx,tsx,mdx}',
    './src/components/**/*.{js,ts,jsx,tsx,mdx}',
    './src/app/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['var(--font-sans)', 'Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
        mono: ['var(--font-mono)', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
      colors: {
        // Single brand accent (iris). Neutrals stay on Tailwind's zinc scale.
        brand: {
          50: '#f0f0ff',
          100: '#e3e3fd',
          200: '#cbcbfa',
          300: '#a9a8f5',
          400: '#8482ee',
          500: '#6764e4',
          600: '#5450d6',
          700: '#4540bb',
          800: '#393697',
          900: '#323177',
          950: '#1e1d45',
        },
      },
      boxShadow: {
        '2xs': '0 1px 0 0 rgb(0 0 0 / 0.03)',
        xs: '0 1px 2px 0 rgb(0 0 0 / 0.04)',
        card: '0 0 0 1px rgb(24 24 27 / 0.06), 0 1px 2px -1px rgb(24 24 27 / 0.06), 0 2px 4px 0 rgb(24 24 27 / 0.03)',
        'card-hover': '0 0 0 1px rgb(24 24 27 / 0.09), 0 4px 8px -2px rgb(24 24 27 / 0.08), 0 8px 24px -4px rgb(24 24 27 / 0.06)',
        pop: '0 0 0 1px rgb(24 24 27 / 0.08), 0 12px 32px -8px rgb(24 24 27 / 0.18), 0 4px 8px -4px rgb(24 24 27 / 0.08)',
        'inner-top': 'inset 0 1px 0 0 rgb(255 255 255 / 0.12)',
      },
      letterSpacing: {
        tightest: '-0.035em',
      },
      keyframes: {
        'fade-in': { from: { opacity: '0' }, to: { opacity: '1' } },
        'fade-up': { from: { opacity: '0', transform: 'translateY(6px)' }, to: { opacity: '1', transform: 'translateY(0)' } },
        shimmer: { '100%': { transform: 'translateX(100%)' } },
      },
      animation: {
        'fade-in': 'fade-in 0.2s ease-out both',
        'fade-up': 'fade-up 0.35s cubic-bezier(0.16, 1, 0.3, 1) both',
        shimmer: 'shimmer 1.6s infinite',
      },
    },
  },
  plugins: [],
};

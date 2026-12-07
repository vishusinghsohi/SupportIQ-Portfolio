/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#0b1830',
        teal: '#19b7a4',
        canvas: '#f4f7fb',
      },
    },
  },
  plugins: [],
}

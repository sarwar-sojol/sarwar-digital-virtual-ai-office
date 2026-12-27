/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        gather: {
          bg: "#202540",
          panel: "#282d4e",
          raised: "#333a64",
          line: "#3d4470",
          muted: "#a6abd0",
          accent: "#6c72ff",
          accentHover: "#7d83ff",
          mint: "#06d6a0",
          warn: "#ffb547",
          danger: "#ff5c7a",
        },
      },
    },
  },
  plugins: [],
};

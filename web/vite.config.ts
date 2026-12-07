import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
// `base: './'` : chemins relatifs, le site fonctionne sous n'importe quel sous-dossier (GitHub Pages : /nom-du-depot/).
// La navigation par « #/o/<id> » n'a besoin d'aucune redirection côté serveur.
export default defineConfig({
  base: './',
  plugins: [react()],
  // serveur de développement : accepter les tunnels ngrok (test sur un autre appareil)
  server: { allowedHosts: ['.ngrok-free.dev', '.ngrok-free.app'] },
})

// Worker de la carte : image d'ensemble (relief + brouillard + courbes) et rendu détaillé d'une zone,
// calculés hors du fil principal pour que la navigation reste fluide.
import { calculerZone, peindreEnsemble, type ChampImage, type DonneesZone, type Tampon } from './relief'

let zone: DonneesZone | null = null
let ensemble: (ChampImage & { couleurs: string[] }) | null = null
const poste = (m: unknown) => (self as unknown as Worker).postMessage(m)

self.onmessage = async (e: MessageEvent) => {
  const m = e.data
  if (m.type === 'donnees') { zone = m.zone; ensemble = m.ensemble; return }
  if (m.type === 'ensemble' && ensemble) {
    const blob = await peindreEnsemble(ensemble, ensemble.couleurs, m.masque as Float32Array).convertToBlob({ type: 'image/jpeg', quality: 0.9 })
    poste({ type: 'ensemble', id: m.id, blob })
    return
  }
  if (m.type === 'zone' && zone) {
    const { id, tampons, x0, y0, x1, y1, w, h } = m as { id: number; tampons: Tampon[]; x0: number; y0: number; x1: number; y1: number; w: number; h: number }
    const z = calculerZone(zone, tampons, x0, y0, x1, y1, w, h)
    const cv = new OffscreenCanvas(w, h)
    cv.getContext('2d')!.putImageData(new ImageData(z.pixels, w, h), 0, 0)
    const blob = await cv.convertToBlob({ type: 'image/jpeg', quality: 0.9 })
    poste({ type: 'zone', id, blob, cote: z.cote, coteBrouillard: z.coteBrouillard, niveaux: z.niveaux, x0, y0, x1, y1 })
  }
}

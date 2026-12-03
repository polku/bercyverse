// Worker de la carte : image d'ensemble (relief + brouillard + courbes) et rendu détaillé d'une zone,
// calculés hors du fil principal pour que la navigation reste fluide. Les images partent en ImageBitmap transféré :
// les compresser en JPEG pour les décompresser aussitôt coûtait plus que le calcul du relief.
import { calculerZone, peindreEnsemble, type ChampImage, type DonneesZone, type Tampon } from './relief'

let zone: DonneesZone | null = null
let ensemble: (ChampImage & { couleurs: string[] }) | null = null
const poste = (m: unknown, transfert: Transferable[] = []) => (self as unknown as Worker).postMessage(m, transfert)

self.onmessage = (e: MessageEvent) => {
  const m = e.data
  if (m.type === 'donnees') { zone = m.zone; ensemble = m.ensemble; return }
  if (m.type === 'ensemble' && ensemble) {
    const img = peindreEnsemble(ensemble, ensemble.couleurs, m.masque as Float32Array).transferToImageBitmap()
    poste({ type: 'ensemble', id: m.id, img }, [img])
    return
  }
  if (m.type === 'zone' && zone) {
    const { id, tampons, x0, y0, x1, y1, w, h } = m as { id: number; tampons: Tampon[]; x0: number; y0: number; x1: number; y1: number; w: number; h: number }
    const z = calculerZone(zone, tampons, x0, y0, x1, y1, w, h)
    const cv = new OffscreenCanvas(w, h)
    cv.getContext('2d')!.putImageData(new ImageData(z.pixels, w, h), 0, 0)
    const img = cv.transferToImageBitmap()
    poste({ type: 'zone', id, masque: (m as { masque?: number }).masque, img, cote: z.cote, coteBrouillard: z.coteBrouillard, niveaux: z.niveaux, x0, y0, x1, y1 }, [img])
  }
}

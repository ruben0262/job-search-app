/** The map's painter on a thread of its own (`painting.ts`): told what to show, it sends back each picture. */
import { painting, type Told } from "./painter";

const tell = painting(() => new OffscreenCanvas(1, 1), (canvas) => {
  const picture = (canvas as OffscreenCanvas).transferToImageBitmap();
  self.postMessage(picture, { transfer: [picture] });
});
self.onmessage = ({ data }: MessageEvent<Told>) => tell(data);

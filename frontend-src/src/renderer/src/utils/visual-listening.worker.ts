type VisionApi = typeof import('@mediapipe/tasks-vision');

type Request = { assets: string } | { frame: ImageBitmap; captured: number };
let model: import('@mediapipe/tasks-vision').FaceLandmarker;
let previous: number[] | null = null;
const features = ['browInnerUp', 'browDownLeft', 'browDownRight', 'eyeSquintLeft', 'eyeSquintRight'];

self.onmessage = async ({ data }: MessageEvent<Request>) => {
  try {
    if ('assets' in data) {
      // MediaPipe loads its WASM glue with importScripts, which needs a classic worker.
      const moduleUrl = data.assets + '/vision_bundle.mjs';
      const { FaceLandmarker, FilesetResolver }: VisionApi = await import(/* @vite-ignore */ moduleUrl);
      const wasm = await FilesetResolver.forVisionTasks(data.assets);
      model = await FaceLandmarker.createFromOptions(wasm, {
        baseOptions: { modelAssetPath: data.assets + '/face_landmarker.task', delegate: 'CPU' },
        canvas: new OffscreenCanvas(1, 1),
        runningMode: 'VIDEO', numFaces: 2, outputFaceBlendshapes: true,
        minFacePresenceConfidence: 0.65, minTrackingConfidence: 0.65,
      });
      self.postMessage({ type: 'ready' });
      return;
    }
    try {
      const result = model.detectForVideo(data.frame, data.captured);
      if (result.faceBlendshapes.length !== 1) {
        previous = null;
        self.postMessage({ type: 'missing' });
        return;
      }
      const scores = new Map(result.faceBlendshapes[0].categories.map(c => [c.categoryName, c.score]));
      const values = features.map(name => scores.get(name) ?? 0);
      // Successive upper-face changes avoid counting mouth movement from ordinary speech.
      const activity = previous && Math.min(1, values.reduce((sum, v, i) =>
        sum + Math.abs(v - previous![i]), 0) * 4 / values.length);
      previous = values;
      const gaze = ((scores.get('eyeLookOutRight') ?? 0) + (scores.get('eyeLookInLeft') ?? 0)
        - (scores.get('eyeLookOutLeft') ?? 0) - (scores.get('eyeLookInRight') ?? 0)) / 2;
      self.postMessage(activity === null ? { type: 'missing' }
        : { type: 'tracked', activity, gaze, captured: data.captured });
    } finally {
      data.frame.close();
    }
  } catch {
    self.postMessage({ type: 'error' });
  }
};

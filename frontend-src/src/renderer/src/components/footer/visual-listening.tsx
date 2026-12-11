import { useEffect, useState } from 'react';
import { IconButton } from '@chakra-ui/react';
import { footerStyles } from './footer-styles';
import { FiEye } from 'react-icons/fi';
import { listeningBehavior } from '@/utils/listening-behavior';
import { toaster } from '@/components/ui/toaster';

export function VisualListening() {
  const [enabled, setEnabled] = useState(false);
  const [status, setStatus] = useState('正在启动');
  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let stream: MediaStream | undefined;
    let worker: Worker | undefined;
    let timer: number | undefined;
    let lastFrame = -1;
    const video = document.createElement('video');
    video.muted = true;
    video.playsInline = true;

    const stop = () => {
      stopped = true;
      window.clearTimeout(timer);
      worker?.terminate();
      stream?.getTracks().forEach(track => track.stop());
      video.srcObject = null;
      listeningBehavior.clearVision();
    };
    const fail = () => {
      if (stopped) return;
      stop();
      setEnabled(false);
      toaster.create({ type: 'error', title: '本地视觉倾听不可用，请检查摄像头权限或浏览器支持。语音倾听仍可使用。' });
    };
    const capture = async () => {
      if (stopped) return;
      if (video.readyState < 2 || video.currentTime === lastFrame) {
        timer = window.setTimeout(capture, 250);
        return;
      }
      lastFrame = video.currentTime;
      const captured = performance.now();
      try {
        const frame = await createImageBitmap(video);
        if (stopped) frame.close();
        else worker!.postMessage({ frame, captured }, [frame]);
      } catch { fail(); }
    };
    const start = async () => {
      try {
        // This private stream never enters the conversation image-capture context.
        stream = await navigator.mediaDevices.getUserMedia({
          audio: false, video: { width: { ideal: 320 }, height: { ideal: 240 }, frameRate: { ideal: 4 } },
        });
        if (stopped) { stop(); return; }
        stream.getVideoTracks()[0].addEventListener('ended', fail, { once: true });
        video.srcObject = stream;
        await video.play();
        if (stopped) return;
        worker = new Worker(new URL('../../utils/visual-listening.worker.ts', import.meta.url));
        worker.onerror = fail;
        worker.onmessageerror = fail;
        worker.onmessage = ({ data }) => {
          if (stopped) return;
          if (data.type === 'error') { fail(); return; }
          if (data.type === 'tracked') {
            listeningBehavior.observe(data.activity, data.gaze, data.captured);
            setStatus('正在跟踪');
          } else {
            listeningBehavior.clearVision();
            setStatus('等待单人入镜');
          }
          timer = window.setTimeout(capture, 250);
        };
        const visualBase = window.location.protocol === 'file:'
        ? new URL('./libs/visual', document.baseURI).href
        : new URL(`${import.meta.env.BASE_URL}libs/visual`, window.location.origin).href;
      worker.postMessage({ assets: visualBase });
      } catch { fail(); }
    };
    void start();
    return stop;
  }, [enabled]);

  const label = enabled ? `关闭本地视觉倾听（${status}）` : '开启本地视觉倾听（摄像头仅在本机处理）';
  return (
    <IconButton aria-label={label} title={label} aria-pressed={enabled}
      color={enabled ? 'var(--xp-accent-ink)' : 'var(--xp-soft)'}
      bg={enabled ? 'var(--xp-accent-grad)' : 'var(--xp-panel)'}
      border="1px solid"
      borderColor={enabled ? 'transparent' : 'var(--xp-line)'}
      _hover={{
        bg: enabled ? 'var(--xp-accent-grad-hover)' : 'var(--xp-panel-hover)',
        borderColor: 'var(--xp-line-strong)',
        color: enabled ? 'var(--xp-accent-ink)' : 'var(--xp-heading)',
      }}
      {...footerStyles.footer.actionButton}
      onClick={() => { setStatus('正在启动'); setEnabled(value => !value); }}>
      <FiEye />
    </IconButton>
  );
}

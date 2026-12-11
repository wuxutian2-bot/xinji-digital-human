import {
  createContext, useMemo, useContext, useState, useCallback,
} from 'react';
import { useLocalStorage } from '@/hooks/utils/use-local-storage';
import { useWebSocket } from './websocket-context';
import { useAppTheme } from './theme-context';

/**
 * Background file interface
 * @interface BackgroundFile
 */
interface BackgroundFile {
  name: string;
  url: string;
}

/**
 * Background URL context state interface
 * @interface BgUrlContextState
 */
export interface BgUrlContextState {
  backgroundUrl: string;
  setBackgroundUrl: (url: string) => void;
  backgroundFiles: BackgroundFile[];
  setBackgroundFiles: (files: BackgroundFile[]) => void;
  resetBackground: () => void;
  addBackgroundFile: (file: BackgroundFile) => void;
  removeBackgroundFile: (name: string) => void;
  isDefaultBackground: boolean;
  useCameraBackground: boolean;
  setUseCameraBackground: (use: boolean) => void;
}

/**
 * Create the background URL context
 */
const BgUrlContext = createContext<BgUrlContextState | null>(null);

/**
 * Background URL Provider Component
 * @param {Object} props - Provider props
 * @param {React.ReactNode} props.children - Child components
 */
export function BgUrlProvider({ children }: { children: React.ReactNode }) {
  const { baseUrl } = useWebSocket();
  const { theme } = useAppTheme();
  const STARRY_DEFAULT_BG = `${baseUrl}/bg/ceiling-window-room-night.jpeg`;
  const MORNING_DEFAULT_BG = `${baseUrl}/bg/room-interior-illustration.jpeg`;
  const DEFAULT_BACKGROUND =
    theme === 'morning' ? MORNING_DEFAULT_BG : STARRY_DEFAULT_BG;

  // Local storage for persistent background URL
  const [storedBackgroundUrl, setBackgroundUrl] = useLocalStorage<string>(
    'backgroundUrl',
    STARRY_DEFAULT_BG,
  );

  // When the user hasn't picked a custom background, follow the active theme's default room.
  const isThemeDefaultBg =
    !storedBackgroundUrl ||
    storedBackgroundUrl.endsWith('/bg/ceiling-window-room-night.jpeg') ||
    storedBackgroundUrl.endsWith('/bg/room-interior-illustration.jpeg');
  const backgroundUrl = isThemeDefaultBg ? DEFAULT_BACKGROUND : storedBackgroundUrl;

  // State for background files list
  const [backgroundFiles, setBackgroundFiles] = useState<BackgroundFile[]>([]);

  // Reset background to default
  const resetBackground = useCallback(() => {
    setBackgroundUrl(DEFAULT_BACKGROUND);
  }, [setBackgroundUrl, DEFAULT_BACKGROUND]);

  // Add new background file
  const addBackgroundFile = useCallback((file: BackgroundFile) => {
    setBackgroundFiles((prev) => [...prev, file]);
  }, []);

  // Remove background file
  const removeBackgroundFile = useCallback((name: string) => {
    setBackgroundFiles((prev) => prev.filter((file) => file.name !== name));
  }, []);

  // Check if current background is default
  const isDefaultBackground = useMemo(
    () => isThemeDefaultBg,
    [isThemeDefaultBg],
  );

  const [useCameraBackground, setUseCameraBackground] = useState<boolean>(false);

  // Memoized context value
  const contextValue = useMemo(() => ({
    backgroundUrl,
    setBackgroundUrl,
    backgroundFiles,
    setBackgroundFiles,
    resetBackground,
    addBackgroundFile,
    removeBackgroundFile,
    isDefaultBackground,
    useCameraBackground,
    setUseCameraBackground,
  }), [backgroundUrl, setBackgroundUrl, backgroundFiles, resetBackground, addBackgroundFile, removeBackgroundFile, isDefaultBackground, useCameraBackground]);

  return (
    <BgUrlContext.Provider value={contextValue}>
      {children}
    </BgUrlContext.Provider>
  );
}

/**
 * Custom hook to use the background URL context
 * @throws {Error} If used outside of BgUrlProvider
 */
export function useBgUrl() {
  const context = useContext(BgUrlContext);

  if (!context) {
    throw new Error('useBgUrl must be used within a BgUrlProvider');
  }

  return context;
}

import { Box, Text } from '@chakra-ui/react';
import { useTranslation } from 'react-i18next';
import { useAiState } from '@/context/ai-state-context';
import { footerStyles } from './footer-styles';

function AIStateIndicator(): JSX.Element {
  const { t } = useTranslation();
  const { aiState } = useAiState();
  const styles = footerStyles.aiIndicator;

  const isSpeaking = aiState === 'thinking-speaking';
  const isListening = aiState === 'listening';
  const dotColor = isSpeaking ? 'var(--xp-amber)' : isListening ? 'var(--xp-violet)' : 'var(--xp-cyan)';

  return (
    <Box {...styles.container}>
      <img
        src="/ppt-assets/crystal-ball.png"
        alt=""
        aria-hidden="true"
        style={{ width: '18px', height: '18px', objectFit: 'contain' }}
      />
      <Box
        w="7px"
        h="7px"
        borderRadius="full"
        bg={dotColor}
        boxShadow={`0 0 8px ${dotColor}`}
      />
      <Text {...styles.text}>协调器 · {t(`aiState.${aiState}`)}</Text>
    </Box>
  );
}

export default AIStateIndicator;

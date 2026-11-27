import { Box } from '@chakra-ui/react';
import React, { memo } from 'react';
import { useTranslation } from 'react-i18next';
import { canvasStyles } from './canvas-styles';
import { useWSStatus } from '@/hooks/canvas/use-ws-status';

interface StatusContentProps {
  textKey: string
}

const StatusContent: React.FC<StatusContentProps> = ({ textKey }) => {
  const { t } = useTranslation();
  return <>{t(textKey)} · 分层安全本机守护</>;
};
const MemoizedStatusContent = memo(StatusContent);

const WebSocketStatus = memo((): JSX.Element => {
  const {
    color, textKey, handleClick, isDisconnected,
  } = useWSStatus();

  const dotColor = color === 'green.500' ? '#43F2FA' : color === 'yellow.500' ? '#FCD34D' : '#FCA5A5';

  return (
    <Box
      {...canvasStyles.wsStatus.container}
      onClick={handleClick}
      cursor={isDisconnected ? 'pointer' : 'default'}
      _hover={{
        opacity: isDisconnected ? 0.85 : 1,
      }}
    >
      <img
        src="/ppt-assets/shield.png"
        alt=""
        aria-hidden="true"
        style={{ width: '20px', height: '20px', objectFit: 'contain' }}
      />
      <Box
        w="7px"
        h="7px"
        borderRadius="full"
        bg={dotColor}
        boxShadow={`0 0 8px ${dotColor}`}
      />
      <MemoizedStatusContent textKey={textKey} />
    </Box>
  );
});

WebSocketStatus.displayName = 'WebSocketStatus';

export default WebSocketStatus;

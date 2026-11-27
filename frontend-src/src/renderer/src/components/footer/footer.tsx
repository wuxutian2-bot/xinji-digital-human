/* eslint-disable react/require-default-props */
import {
  Box, Textarea, IconButton, HStack,
} from '@chakra-ui/react';
import { BsMicFill } from 'react-icons/bs';
import { IoHandRightSharp } from 'react-icons/io5';
import { FiChevronDown } from 'react-icons/fi';
import { memo } from 'react';
import { useTranslation } from 'react-i18next';
import { InputGroup } from '@/components/ui/input-group';
import { footerStyles } from './footer-styles';
import { VisualListening } from './visual-listening';
import AIStateIndicator from './ai-state-indicator';
import { useFooter } from '@/hooks/footer/use-footer';
import { SupportChoices } from '@/components/companion/companion-controls';

interface FooterProps {
  isCollapsed?: boolean
  onToggle?: () => void
}

interface ToggleButtonProps {
  isCollapsed: boolean
  onToggle?: () => void
}

interface ActionButtonsProps {
  micOn: boolean
  onMicToggle: () => void
  onInterrupt: () => void
}

interface MessageInputProps {
  value: string
  onChange: (e: React.ChangeEvent<HTMLTextAreaElement>) => void
  onKeyDown: (e: React.KeyboardEvent<HTMLTextAreaElement>) => void
  onCompositionStart: () => void
  onCompositionEnd: () => void
}

const ToggleButton = memo(({ isCollapsed, onToggle }: ToggleButtonProps) => (
  <Box
    {...footerStyles.footer.toggleButton}
    onClick={onToggle}
    color="#7AE8F5"
    style={{
      transform: isCollapsed ? 'rotate(180deg)' : 'rotate(0deg)',
    }}
  >
    <FiChevronDown />
  </Box>
));

ToggleButton.displayName = 'ToggleButton';

const ActionButtons = memo(({ micOn, onMicToggle, onInterrupt }: ActionButtonsProps) => (
  <HStack gap={2.5}>
    <IconButton
      aria-label={micOn ? '关闭麦克风' : '开启麦克风'}
      title={micOn ? '本机语音识别已开启（点击关闭）' : '开启本机 SenseVoice 语音交流'}
      bg={micOn ? 'linear-gradient(135deg, #3FEBF5 0%, #149EC8 100%)' : 'rgba(18, 46, 84, 0.88)'}
      color={micOn ? '#051933' : '#7AE8F5'}
      border="1.5px solid"
      borderColor={micOn ? '#6FF7FF' : 'rgba(72, 218, 238, 0.48)'}
      boxShadow={micOn ? '0 0 18px rgba(60, 230, 238, 0.5)' : '0 4px 14px rgba(4, 15, 34, 0.4)'}
      _hover={{
        bg: micOn ? '#4BF2FA' : 'rgba(26, 66, 118, 0.95)',
        borderColor: '#4BF2FA',
      }}
      {...footerStyles.footer.actionButton}
      onClick={onMicToggle}
    >
      {micOn ? (
        <BsMicFill size="20" />
      ) : (
        <img
          src="/ppt-assets/headphones.png"
          alt=""
          style={{ width: '32px', height: '32px', objectFit: 'contain' }}
        />
      )}
    </IconButton>
    <VisualListening />
    <IconButton
      aria-label="打断回应"
      title="打断当前语音与动作，立即恢复倾听"
      bg="rgba(34, 52, 86, 0.88)"
      color="#F7C968"
      border="1.5px solid"
      borderColor="rgba(247, 201, 104, 0.52)"
      boxShadow="0 4px 14px rgba(4, 15, 34, 0.4)"
      _hover={{
        bg: 'rgba(54, 78, 122, 0.95)',
        borderColor: '#F9D984',
      }}
      {...footerStyles.footer.actionButton}
      onClick={onInterrupt}
    >
      <IoHandRightSharp size="20" />
    </IconButton>
  </HStack>
));

ActionButtons.displayName = 'ActionButtons';

const MessageInput = memo(({
  value,
  onChange,
  onKeyDown,
  onCompositionStart,
  onCompositionEnd,
}: MessageInputProps) => {
  const { t } = useTranslation();

  return (
    <InputGroup flex={1}>
      <Box position="relative" width="100%">
        <Textarea
          value={value}
          onChange={onChange}
          onKeyDown={onKeyDown}
          onCompositionStart={onCompositionStart}
          onCompositionEnd={onCompositionEnd}
          placeholder={`${t('footer.typeYourMessage')}（可随时说“先别给建议，我想先说说”或“现在可以给建议了”，按 Enter 发送）`}
          {...footerStyles.footer.input}
        />
        <img
          src="/ppt-assets/chibi-laptop.png"
          alt=""
          aria-hidden="true"
          style={{
            position: 'absolute',
            right: '14px',
            bottom: '6px',
            height: '54px',
            width: 'auto',
            pointerEvents: 'none',
            opacity: 0.94,
            filter: 'drop-shadow(0 4px 10px rgba(3, 12, 28, 0.55))',
          }}
        />
      </Box>
    </InputGroup>
  );
});

MessageInput.displayName = 'MessageInput';

function Footer({ isCollapsed = false, onToggle }: FooterProps): JSX.Element {
  const {
    inputValue,
    handleInputChange,
    handleKeyPress,
    handleCompositionStart,
    handleCompositionEnd,
    handleInterrupt,
    handleMicToggle,
    micOn,
  } = useFooter();

  return (
    <Box {...footerStyles.footer.container(isCollapsed)}>
      <ToggleButton isCollapsed={isCollapsed} onToggle={onToggle} />
      <Box
        display="flex"
        alignItems="center"
        justifyContent="space-between"
        px="5"
        pb="1.5"
        gap="3"
        flexWrap="wrap"
      >
        <SupportChoices />
        <AIStateIndicator />
      </Box>

      <Box pt="0.5" px="5">
        <HStack width="100%" gap={3} alignItems="center">
          <ActionButtons
            micOn={micOn}
            onMicToggle={handleMicToggle}
            onInterrupt={handleInterrupt}
          />

          <MessageInput
            value={inputValue}
            onChange={handleInputChange}
            onKeyDown={handleKeyPress}
            onCompositionStart={handleCompositionStart}
            onCompositionEnd={handleCompositionEnd}
          />
        </HStack>
      </Box>
    </Box>
  );
}

export default Footer;

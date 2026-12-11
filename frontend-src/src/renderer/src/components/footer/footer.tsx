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
      bg={micOn ? 'var(--xp-accent-grad)' : 'var(--xp-panel)'}
      color={micOn ? 'var(--xp-accent-ink)' : 'var(--xp-accent)'}
      border="1px solid"
      borderColor={micOn ? 'transparent' : 'var(--xp-line)'}
      boxShadow={micOn ? 'var(--xp-accent-glow)' : 'none'}
      _hover={{
        bg: micOn ? 'var(--xp-accent-grad-hover)' : 'var(--xp-panel-hover)',
        borderColor: 'var(--xp-line-strong)',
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
      bg="var(--xp-panel)"
      color="var(--xp-amber)"
      border="1px solid"
      borderColor="var(--xp-line)"
      _hover={{
        bg: 'var(--xp-amber-soft)',
        borderColor: 'var(--xp-line-strong)',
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

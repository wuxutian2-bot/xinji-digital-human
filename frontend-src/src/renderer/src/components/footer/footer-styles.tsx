import { SystemStyleObject } from '@chakra-ui/react';

interface FooterStyles {
  container: (isCollapsed: boolean) => SystemStyleObject
  toggleButton: SystemStyleObject
  actionButton: SystemStyleObject
  input: SystemStyleObject
  attachButton: SystemStyleObject
}

interface AIIndicatorStyles {
  container: SystemStyleObject
  text: SystemStyleObject
}

export const footerStyles: {
  footer: FooterStyles
  aiIndicator: AIIndicatorStyles
} = {
  footer: {
    container: (isCollapsed) => ({
      background: isCollapsed ? 'transparent' : 'var(--xp-footer-bg)',
      backdropFilter: isCollapsed ? 'none' : 'blur(18px)',
      borderTop: isCollapsed ? 'none' : '1px solid var(--xp-line)',
      boxShadow: isCollapsed ? 'none' : 'var(--xp-glass-shadow)',
      transform: isCollapsed ? 'translateY(calc(100% - 24px))' : 'translateY(0)',
      transition: 'all 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
      height: '100%',
      position: 'relative',
      overflow: isCollapsed ? 'visible' : 'hidden',
      pb: '3',
    }),
    toggleButton: {
      height: '20px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      cursor: 'pointer',
      color: 'var(--xp-soft)',
      _hover: { color: 'var(--xp-heading)' },
      bg: 'transparent',
      transition: 'all 0.25s cubic-bezier(0.4, 0, 0.2, 1)',
    },
    actionButton: {
      borderRadius: '14px',
      width: '54px',
      height: '66px',
      minW: '54px',
      transition: 'all 0.2s ease',
    },
    input: {
      bg: 'var(--xp-input-bg)',
      border: '1px solid var(--xp-line)',
      boxShadow: 'inset 0 1px 4px rgba(0, 0, 0, 0.08)',
      height: '66px',
      borderRadius: '16px',
      fontSize: '15px',
      pl: '4',
      pr: '78px',
      color: 'var(--xp-text)',
      _placeholder: {
        color: 'var(--xp-muted)',
      },
      _focus: {
        border: '1.5px solid var(--xp-accent)',
        bg: 'var(--xp-input-focus-bg)',
        boxShadow: '0 0 0 3px var(--xp-accent-soft)',
        outline: 'none',
      },
      resize: 'none',
      minHeight: '66px',
      maxHeight: '66px',
      py: '2.5',
      lineHeight: '1.4',
      overflowY: 'auto',
      scrollbarWidth: 'none',
      '&::-webkit-scrollbar': {
        display: 'none',
      },
    },
    attachButton: {
      position: 'absolute',
      left: '1',
      top: '50%',
      transform: 'translateY(-50%)',
      color: 'var(--xp-soft)',
      zIndex: 2,
      _hover: {
        bg: 'transparent',
        color: 'var(--xp-heading)',
      },
    },
  },
  aiIndicator: {
    container: {
      bg: 'var(--xp-panel)',
      color: 'var(--xp-text)',
      border: '1px solid var(--xp-line)',
      borderRadius: '999px',
      px: '13px',
      height: '32px',
      display: 'inline-flex',
      alignItems: 'center',
      justifyContent: 'center',
      gap: '7px',
      overflow: 'hidden',
    },
    text: {
      fontSize: '12px',
      fontWeight: '600',
      letterSpacing: '0.02em',
      whiteSpace: 'nowrap',
      overflow: 'hidden',
      textOverflow: 'ellipsis',
    },
  },
};

import { SystemStyleObject } from '@chakra-ui/react';

export const inputSubtitleStyles = {
  container: {
    display: 'flex',
    alignItems: 'flex-end',
    justifyContent: 'center',
    maxW: 'fit-content',
    position: 'absolute' as const,
    bottom: '120px',
    left: '50%',
    transform: 'translateX(-50%)',
    zIndex: 1000,
    userSelect: 'none',
    willChange: 'transform',
    padding: 0,
  },

  box: {
    w: '400px',
    rounded: '2xl',
    overflow: 'hidden',
    boxShadow: 'var(--xp-stage-pill-shadow)',
    bg: 'var(--xp-subtitle-bg)',
    border: '1px solid var(--xp-stage-pill-line)',
    backdropFilter: 'blur(12px)',
    css: { WebkitUserSelect: 'none' },
  },

  messageStack: {
    p: '3',
    gap: 1,
    alignItems: 'stretch',
    justify: 'flex-end',
  },

  messageText: {
    color: 'var(--xp-heading)',
    fontSize: 'sm',
    lineHeight: '1.5',
    transition: 'all 0.3s',
  },

  statusBox: {
    bg: 'var(--xp-panel-2)',
    p: '3',
    borderTop: '1px solid',
    borderColor: 'var(--xp-line-soft)',
  },

  statusText: {
    fontSize: 'xs',
    color: 'var(--xp-soft)',
    transition: 'all 0.3s',
  },

  iconButton: {
    size: 'xs',
    variant: 'ghost',
    color: 'var(--xp-soft)',
    _hover: { bg: 'var(--xp-panel-hover)', color: 'var(--xp-heading)' },
  },

  inputBox: {
    bg: 'var(--xp-panel-2)',
    borderTop: '1px solid',
    borderColor: 'var(--xp-line-soft)',
  },

  input: {
    size: 'sm',
    bg: 'var(--xp-input-bg)',
    color: 'var(--xp-text)',
    _placeholder: { color: 'var(--xp-muted)' },
    borderColor: 'var(--xp-line)',
    _focus: {
      borderColor: 'var(--xp-accent)',
      outline: 'none',
    },
    flex: '1',
  },

  sendButton: {
    p: '1.5',
    bg: 'var(--xp-accent-soft)',
    rounded: 'lg',
    _hover: { bg: 'var(--xp-panel-hover)' },
    transition: 'colors',
    color: 'var(--xp-accent)',
    size: 'sm',
  },

  draggableContainer: (isDragging: boolean): SystemStyleObject => ({
    cursor: isDragging ? 'grabbing' : 'grab',
    transition: isDragging ? 'none' : 'transform 0.1s ease',
    _active: { cursor: 'grabbing' },
  }),

  closeButton: {
    position: 'absolute' as const,
    top: 0,
    right: 0,
    size: '2xs',
    minW: '6',
    height: '6',
    padding: 0,
    variant: 'ghost',
    color: 'var(--xp-muted)',
    bg: 'transparent',
    _hover: {
      bg: 'var(--xp-panel-hover)',
      color: 'var(--xp-heading)',
    },
    zIndex: 10,
  },
} as const;

import { css } from '@emotion/react';

const isElectron = window.api !== undefined;

const commonStyles = {
  scrollbar: {
    '&::-webkit-scrollbar': {
      width: '5px',
    },
    '&::-webkit-scrollbar-track': {
      bg: 'var(--xp-scroll-track)',
      borderRadius: 'full',
    },
    '&::-webkit-scrollbar-thumb': {
      bg: 'var(--xp-scroll-thumb)',
      borderRadius: 'full',
    },
  },
  panel: {
    border: '1px solid',
    borderColor: 'var(--xp-line)',
    borderRadius: '16px',
    bg: 'var(--xp-panel-2)',
  },
  title: {
    fontSize: 'lg',
    fontWeight: 'semibold',
    color: 'var(--xp-heading)',
    mb: 4,
  },
};

export const sidebarStyles = {
  sidebar: {
    container: (isCollapsed: boolean) => ({
      position: 'absolute' as const,
      left: 0,
      top: 0,
      height: '100%',
      width: 'min(450px, calc(100vw - 24px))',
      background: 'var(--xp-sidebar-bg)',
      transform: isCollapsed
        ? 'translateX(calc(-100% + 24px))'
        : 'translateX(0)',
      transition: 'all 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
      display: 'flex',
      flexDirection: 'column' as const,
      gap: 2,
      overflow: isCollapsed ? 'visible' : 'hidden',
      pb: '3',
    }),
    toggleButton: {
      position: 'absolute',
      right: 0,
      top: 0,
      width: '24px',
      height: '100%',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      cursor: 'pointer',
      color: 'var(--xp-soft)',
      _hover: { color: 'var(--xp-heading)', bg: 'var(--xp-panel-hover)' },
      bg: 'transparent',
      transition: 'all 0.25s cubic-bezier(0.4, 0, 0.2, 1)',
      zIndex: 5,
    },
    content: {
      flex: 1,
      width: '100%',
      display: 'flex',
      flexDirection: 'column' as const,
      gap: 2,
      overflow: 'hidden',
    },
    header: {
      width: '100%',
      display: 'flex',
      alignItems: 'center',
      gap: 1,
      p: 2,
    },
  },

  chatHistoryPanel: {
    container: {
      flex: 1,
      overflow: 'hidden',
      px: 4,
      display: 'flex',
      flexDirection: 'column',
    },
    title: commonStyles.title,
    messageList: {
      ...commonStyles.panel,
      p: 4,
      width: '97%',
      flex: 1,
      overflowY: 'auto',
      css: {
        ...commonStyles.scrollbar,
        scrollPaddingBottom: '1rem',
      },
      display: 'flex',
      flexDirection: 'column',
      gap: 2,
    },
  },

  systemLogPanel: {
    container: {
      width: '100%',
      overflow: 'hidden',
      px: 4,
      minH: '200px',
      marginTop: 'auto',
    },
    title: commonStyles.title,
    logList: {
      ...commonStyles.panel,
      p: 4,
      height: '200px',
      overflowY: 'auto',
      fontFamily: 'mono',
      css: commonStyles.scrollbar,
    },
    entry: {
      p: 2,
      borderRadius: 'md',
      _hover: {
        bg: 'var(--xp-panel-hover)',
      },
    },
  },

  chatBubble: {
    container: {
      display: 'flex',
      position: 'relative',
      _hover: {
        bg: 'var(--xp-panel-hover)',
      },
      py: 1,
      px: 2,
      borderRadius: 'md',
    },
    message: {
      maxW: '90%',
      bg: 'transparent',
      p: 2,
    },
    text: {
      fontSize: 'xs',
      color: 'var(--xp-text)',
    },
    dot: {
      position: 'absolute',
      w: '2',
      h: '2',
      borderRadius: 'full',
      bg: 'var(--xp-accent)',
      top: '2',
    },
  },

  historyDrawer: {
    listContainer: {
      flex: 1,
      overflowY: 'auto',
      px: 4,
      py: 2,
      css: commonStyles.scrollbar,
    },
    historyItem: {
      mb: 3,
      p: 3.5,
      borderRadius: '14px',
      bg: 'var(--xp-panel-2)',
      border: '1px solid var(--xp-line)',
      cursor: 'pointer',
      transition: 'all 0.2s',
      _hover: {
        bg: 'var(--xp-panel-hover)',
        borderColor: 'var(--xp-line-strong)',
      },
    },
    historyItemSelected: {
      bg: 'var(--xp-accent-soft)',
      borderLeft: '4px solid',
      borderColor: 'var(--xp-accent)',
    },
    historyHeader: {
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      mb: 1.5,
    },
    timestamp: {
      fontSize: 'xs',
      color: 'var(--xp-muted)',
      fontFamily: 'mono',
    },
    deleteButton: {
      variant: 'ghost' as const,
      colorScheme: 'red' as const,
      size: 'sm' as const,
      color: 'var(--xp-danger)',
      opacity: 0.85,
      _hover: {
        opacity: 1,
        bg: 'var(--xp-danger-bg)',
      },
    },
    messagePreview: {
      fontSize: 'sm',
      color: 'var(--xp-text)',
      noOfLines: 2,
      overflow: 'hidden',
      textOverflow: 'ellipsis',
    },
    drawer: {
      content: {
        background: 'var(--xp-panel-solid)',
        color: 'var(--xp-text)',
        borderRight: '1px solid var(--xp-line)',
        maxWidth: '440px',
        marginTop: isElectron ? '30px' : '0',
        height: isElectron ? 'calc(100vh - 30px)' : '100vh',
      },
      title: {
        color: 'var(--xp-heading)',
      },
      closeButton: {
        color: 'var(--xp-soft)',
      },
      actionButton: {
        color: 'var(--xp-accent)',
        borderColor: 'var(--xp-line-strong)',
        variant: 'outline' as const,
      },
    },
  },

  cameraPanel: {
    container: {
      width: '97%',
      overflow: 'hidden',
      px: 4,
      minH: '240px',
    },
    header: {
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      mb: 4,
    },
    title: commonStyles.title,
    videoContainer: {
      ...commonStyles.panel,
      width: '100%',
      height: '240px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      overflow: 'hidden',
      transition: 'all 0.2s',
    },
    video: {
      width: '100%',
      height: '100%',
      objectFit: 'cover' as const,
      transform: 'scaleX(-1)',
      borderRadius: '8px',
      display: 'block',
    } as const,
  },

  screenPanel: {
    container: {
      width: '97%',
      overflow: 'hidden',
      px: 4,
      minH: '240px',
    },
    header: {
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      mb: 4,
    },
    title: commonStyles.title,
    screenContainer: {
      ...commonStyles.panel,
      width: '100%',
      height: '240px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      overflow: 'hidden',
      transition: 'all 0.2s',
    },
    video: {
      width: '100%',
      height: '100%',
      objectFit: 'cover' as const,
      borderRadius: '8px',
      display: 'block',
    } as const,
  },

  browserPanel: {
    container: {
      width: '97%',
      overflow: 'hidden',
      px: 4,
      minH: '240px',
    },
    header: {
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      mb: 4,
    },
    title: commonStyles.title,
    browserContainer: {
      ...commonStyles.panel,
      width: '100%',
      height: '240px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      overflow: 'hidden',
      transition: 'all 0.2s',
      cursor: 'pointer',
      _hover: {
        bg: 'var(--xp-panel-hover)',
      },
    },
    iframe: {
      width: '100%',
      height: '100%',
      border: 'none',
      borderRadius: '8px',
    } as const,
  },

  bottomTab: {
    container: {
      width: '97%',
      px: 4,
      position: 'relative' as const,
      zIndex: 0,
    },
    tabs: {
      width: '100%',
      bg: 'var(--xp-panel-2)',
      border: '1px solid var(--xp-line)',
      borderRadius: 'lg',
      p: '1',
    },
    list: {
      borderBottom: 'none',
      gap: '2',
    },
    trigger: {
      color: 'var(--xp-soft)',
      display: 'flex',
      alignItems: 'center',
      gap: 2,
      px: 3,
      py: 2,
      borderRadius: 'md',
      _hover: {
        color: 'var(--xp-heading)',
        bg: 'var(--xp-panel-hover)',
      },
      _selected: {
        color: 'var(--xp-accent-ink)',
        bg: 'var(--xp-accent)',
      },
    },
  },

  groupDrawer: {
    section: {
      mb: 6,
    },
    sectionTitle: {
      fontSize: 'lg',
      fontWeight: 'semibold',
      color: 'var(--xp-heading)',
      mb: 3,
    },
    inviteBox: {
      display: 'flex',
      gap: 2,
    },
    input: {
      bg: 'var(--xp-input-bg)',
      border: '1px solid var(--xp-line)',
      color: 'var(--xp-text)',
      _placeholder: {
        color: 'var(--xp-muted)',
      },
    },
    memberList: {
      display: 'flex',
      flexDirection: 'column',
      gap: 2,
    },
    memberItem: {
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      p: 2,
      borderRadius: 'md',
      bg: 'var(--xp-panel-2)',
      border: '1px solid var(--xp-line-soft)',
    },
    memberText: {
      color: 'var(--xp-text)',
      fontSize: 'sm',
    },
    removeButton: {
      size: 'sm',
      color: 'var(--xp-danger)',
      bg: 'transparent',
      _hover: {
        bg: 'var(--xp-danger-bg)',
      },
    },
    button: {
      color: 'var(--xp-accent-ink)',
      bg: 'var(--xp-accent)',
      _hover: {
        opacity: 0.9,
      },
    },
    clipboardButton: {
      color: 'var(--xp-soft)',
      bg: 'transparent',
      _hover: {
        bg: 'var(--xp-panel-hover)',
        color: 'var(--xp-heading)',
      },
      size: 'sm',
    },
  },

  toolCallIndicator: {
    container: {
      pl: '44px',
      my: '1',
      gap: 2,
      width: '100%',
      minHeight: '24px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
    },
    icon: {
      color: 'var(--xp-accent)',
      boxSize: '14px',
    },
    text: {
      fontSize: 'xs',
      color: 'var(--xp-soft)',
      fontStyle: 'italic',
    },
    spinner: {
      size: 'xs',
      color: 'var(--xp-accent)',
      ml: 0,
    },
    completedIcon: {
      color: 'var(--xp-success)',
      boxSize: '14px',
      ml: 0,
    },
    errorIcon: {
      color: 'var(--xp-danger)',
      boxSize: '14px',
      ml: 0,
    },
  },
};

export const chatPanelStyles = css`
  .cs-message-list {
    background: transparent !important;
    padding: 10px 12px !important;
  }

  .cs-message {
    margin: 14px 0 !important;
  }

  .cs-message__content {
    background: var(--xp-bubble-ai-bg) !important;
    border: 1px solid var(--xp-bubble-ai-line) !important;
    box-shadow: var(--xp-glass-shadow) !important;
    border-radius: 6px 16px 16px 16px !important;
    padding: 10px 14px !important;
    color: var(--xp-bubble-ai-ink) !important;
    font-size: 0.94rem !important;
    line-height: 1.65 !important;
    margin-top: 6px !important;
  }

  .cs-message__text {
    padding: 4px 0 !important;
    color: inherit !important;
  }

  .cs-message--outgoing .cs-message__content {
    background: var(--xp-bubble-user-bg) !important;
    border: 1px solid var(--xp-bubble-user-line) !important;
    border-radius: 16px 6px 16px 16px !important;
    color: var(--xp-bubble-user-ink) !important;
    box-shadow: var(--xp-accent-glow) !important;
  }

  .cs-message--outgoing .cs-message__html-content,
  .cs-message--outgoing .cs-message__custom-content,
  .cs-message--outgoing .cs-message__text {
    color: var(--xp-bubble-user-ink) !important;
  }

  .cs-chat-container {
    background: var(--xp-chat-container-bg) !important;
    backdrop-filter: blur(12px) !important;
    border: 1px solid var(--xp-line) !important;
    border-radius: 18px !important;
    padding: 4px !important;
  }

  .cs-main-container {
    border: none !important;
    background: transparent !important;
    width: calc(100% - 26px) !important;
    margin-left: 12px !important;
    padding-bottom: 4px !important;
  }

  .cs-message__sender {
    position: absolute !important;
    top: -2px !important;
    left: 38px !important;
    font-size: 0.78rem !important;
    font-weight: 600 !important;
    color: var(--xp-accent) !important;
  }

  .cs-message__content-wrapper {
    max-width: 84%;
    margin: 0 8px;
  }

  .cs-avatar {
    background: var(--xp-panel-2) !important;
    border: 1.5px solid var(--xp-line-strong) !important;
    color: var(--xp-heading) !important;
    width: 32px !important;
    height: 32px !important;
    font-size: 13px !important;
    font-weight: 700 !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    border-radius: 50% !important;
  }

  .cs-message--outgoing .cs-avatar {
    background: var(--xp-accent-grad) !important;
    border-color: transparent !important;
    color: var(--xp-accent-ink) !important;
  }

  .cs-message__header {
    display: block !important;
    visibility: visible !important;
    opacity: 1 !important;
  }
`;

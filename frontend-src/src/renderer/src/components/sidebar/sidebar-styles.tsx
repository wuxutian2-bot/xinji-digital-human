import { css } from '@emotion/react';

const isElectron = window.api !== undefined;

const commonStyles = {
  scrollbar: {
    '&::-webkit-scrollbar': {
      width: '5px',
    },
    '&::-webkit-scrollbar-track': {
      bg: 'rgba(12, 36, 70, 0.4)',
      borderRadius: 'full',
    },
    '&::-webkit-scrollbar-thumb': {
      bg: 'rgba(60, 230, 238, 0.35)',
      borderRadius: 'full',
    },
  },
  panel: {
    border: '1px solid',
    borderColor: 'rgba(72, 212, 236, 0.32)',
    borderRadius: '16px',
    bg: 'rgba(13, 35, 68, 0.72)',
  },
  title: {
    fontSize: 'lg',
    fontWeight: 'semibold',
    color: '#EAF4FF',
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
      backgroundImage: `linear-gradient(180deg, rgba(6, 22, 49, 0.84) 0%, rgba(9, 31, 66, 0.90) 100%), url('/ppt-assets/bg-starry.png')`,
      backgroundSize: 'cover',
      backgroundPosition: 'left center',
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
      color: '#7CE8F4',
      _hover: { color: '#FFFFFF', bg: 'rgba(60, 230, 238, 0.14)' },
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
        bg: 'whiteAlpha.100',
      },
    },
  },

  chatBubble: {
    container: {
      display: 'flex',
      position: 'relative',
      _hover: {
        bg: 'whiteAlpha.100',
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
      color: '#EAF4FF',
    },
    dot: {
      position: 'absolute',
      w: '2',
      h: '2',
      borderRadius: 'full',
      bg: '#3CE6EE',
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
      borderRadius: '12px',
      bg: 'rgba(19, 46, 82, 0.85)',
      border: '1px solid rgba(72, 212, 236, 0.32)',
      cursor: 'pointer',
      transition: 'all 0.2s',
      _hover: {
        bg: 'rgba(26, 65, 114, 0.92)',
        borderColor: '#3CE6EE',
      },
    },
    historyItemSelected: {
      bg: 'rgba(14, 86, 186, 0.65)',
      borderLeft: '4px solid',
      borderColor: '#3CE6EE',
    },
    historyHeader: {
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      mb: 1.5,
    },
    timestamp: {
      fontSize: 'xs',
      color: '#8CC2F0',
      fontFamily: 'mono',
    },
    deleteButton: {
      variant: 'ghost' as const,
      colorScheme: 'red' as const,
      size: 'sm' as const,
      color: '#FCA5A5',
      opacity: 0.85,
      _hover: {
        opacity: 1,
        bg: 'rgba(248, 113, 113, 0.16)',
      },
    },
    messagePreview: {
      fontSize: 'sm',
      color: '#EAF4FF',
      noOfLines: 2,
      overflow: 'hidden',
      textOverflow: 'ellipsis',
    },
    drawer: {
      content: {
        background: '#081D3D',
        maxWidth: '440px',
        marginTop: isElectron ? '30px' : '0',
        height: isElectron ? 'calc(100vh - 30px)' : '100vh',
      },
      title: {
        color: '#FFFFFF',
      },
      closeButton: {
        color: '#FFFFFF',
      },
      actionButton: {
        color: '#3CE6EE',
        borderColor: '#3CE6EE',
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
        bg: 'whiteAlpha.100',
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
      bg: 'rgba(15, 40, 74, 0.85)',
      borderRadius: 'lg',
      p: '1',
    },
    list: {
      borderBottom: 'none',
      gap: '2',
    },
    trigger: {
      color: '#9EC5E8',
      display: 'flex',
      alignItems: 'center',
      gap: 2,
      px: 3,
      py: 2,
      borderRadius: 'md',
      _hover: {
        color: '#FFFFFF',
        bg: 'whiteAlpha.100',
      },
      _selected: {
        color: '#061B36',
        bg: '#3CE6EE',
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
      color: '#FFFFFF',
      mb: 3,
    },
    inviteBox: {
      display: 'flex',
      gap: 2,
    },
    input: {
      bg: 'rgba(15, 40, 74, 0.85)',
      border: '1px solid rgba(72, 212, 236, 0.35)',
      color: '#FFFFFF',
      _placeholder: {
        color: '#8AB4DB',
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
      bg: 'rgba(15, 40, 74, 0.85)',
    },
    memberText: {
      color: '#FFFFFF',
      fontSize: 'sm',
    },
    removeButton: {
      size: 'sm',
      color: 'red.300',
      bg: 'transparent',
      _hover: {
        bg: 'whiteAlpha.200',
      },
    },
    button: {
      color: '#FFFFFF',
      bg: 'rgba(20, 56, 102, 0.85)',
      _hover: {
        bg: 'rgba(28, 76, 136, 0.95)',
      },
    },
    clipboardButton: {
      color: '#FFFFFF',
      bg: 'transparent',
      _hover: {
        bg: 'whiteAlpha.200',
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
      color: '#3CE6EE',
      boxSize: '14px',
    },
    text: {
      fontSize: 'xs',
      color: '#9EC5E8',
      fontStyle: 'italic',
    },
    spinner: {
      size: 'xs',
      color: '#3CE6EE',
      ml: 0,
    },
    completedIcon: {
      color: '#3CE6EE',
      boxSize: '14px',
      ml: 0,
    },
    errorIcon: {
      color: '#FCA5A5',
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
    background: linear-gradient(135deg, rgba(24, 56, 94, 0.92) 0%, rgba(16, 40, 72, 0.94) 100%) !important;
    border: 1px solid rgba(72, 218, 238, 0.42) !important;
    border-top: 3px solid #3CE6EE !important;
    box-shadow: 0 8px 24px rgba(4, 14, 32, 0.42) !important;
    border-radius: 4px 16px 16px 16px !important;
    padding: 10px 14px !important;
    color: #F2F8FF !important;
    font-size: 0.94rem !important;
    line-height: 1.65 !important;
    margin-top: 6px !important;
  }

  .cs-message__text {
    padding: 4px 0 !important;
    color: inherit !important;
  }

  .cs-message--outgoing .cs-message__content {
    background: linear-gradient(135deg, #0E58C2 0%, #0A3E91 100%) !important;
    border: 1px solid rgba(90, 232, 245, 0.55) !important;
    border-top: 3px solid #53F1FA !important;
    border-radius: 16px 4px 16px 16px !important;
    color: #FFFFFF !important;
    box-shadow: 0 8px 22px rgba(10, 62, 145, 0.45) !important;
  }

  .cs-message--outgoing .cs-message__html-content,
  .cs-message--outgoing .cs-message__custom-content,
  .cs-message--outgoing .cs-message__text {
    color: #FFFFFF !important;
  }

  .cs-chat-container {
    background: rgba(11, 29, 58, 0.66) !important;
    backdrop-filter: blur(12px) !important;
    border: 1px solid rgba(68, 214, 236, 0.30) !important;
    border-radius: 16px !important;
    padding: 4px !important;
    box-shadow: inset 0 1px 0 rgba(120, 230, 250, 0.16) !important;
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
    color: #7CE8F4 !important;
  }

  .cs-message__content-wrapper {
    max-width: 84%;
    margin: 0 8px;
  }

  .cs-avatar {
    background: linear-gradient(135deg, #16488C 0%, #0D2D5E 100%) !important;
    border: 1.5px solid #3CE6EE !important;
    color: white !important;
    width: 32px !important;
    height: 32px !important;
    font-size: 13px !important;
    font-weight: 700 !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    border-radius: 50% !important;
    box-shadow: 0 0 12px rgba(60, 230, 238, 0.35) !important;
  }

  .cs-message--outgoing .cs-avatar {
    background: linear-gradient(135deg, #2CE0EA 0%, #0E6FD4 100%) !important;
    color: #05162E !important;
  }

  .cs-message__header {
    display: block !important;
    visibility: visible !important;
    opacity: 1 !important;
  }
`;

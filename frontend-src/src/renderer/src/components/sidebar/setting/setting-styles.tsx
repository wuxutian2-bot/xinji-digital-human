const isElectron = window.api !== undefined;
export const settingStyles = {
  settingUI: {
    container: {
      width: '100%',
      height: '100%',
      p: 4,
      gap: 4,
      position: 'relative',
      overflowY: 'auto',
      css: {
        '&::-webkit-scrollbar': {
          width: '4px',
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
    },
    header: {
      width: '100%',
      display: 'flex',
      alignItems: 'center',
      gap: 1,
    },
    title: {
      ml: 4,
      fontSize: 'lg',
      fontWeight: 'bold',
      color: 'var(--xp-heading)',
    },
    tabs: {
      root: {
        width: '100%',
        variant: 'plain' as const,
        colorPalette: 'gray',
      },
      content: {},
      trigger: {
        color: 'var(--xp-soft)',
        _selected: {
          color: 'var(--xp-accent)',
          fontWeight: 'semibold',
        },
        _hover: {
          color: 'var(--xp-heading)',
        },
      },
      list: {
        display: 'flex',
        justifyContent: 'flex-start',
        width: '100%',
        borderBottom: '1px solid',
        borderColor: 'var(--xp-line)',
        mb: 4,
        pl: 0,
      },
    },
    footer: {
      width: '100%',
      display: 'flex',
      justifyContent: 'flex-end',
      gap: 2,
      mt: 'auto',
      pt: 4,
      borderTop: '1px solid',
      borderColor: 'var(--xp-line)',
    },
    drawerContent: {
      bg: 'var(--xp-panel-solid)',
      color: 'var(--xp-text)',
      maxWidth: '440px',
      height: isElectron ? 'calc(100vh - 30px)' : '100vh',
      borderRight: '1px solid',
      borderColor: 'var(--xp-line)',
    },
    drawerHeader: {
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      width: '100%',
      position: 'relative',
      px: 6,
      py: 4,
    },
    drawerTitle: {
      color: 'var(--xp-heading)',
      fontSize: 'lg',
      fontWeight: 'semibold',
    },
    closeButton: {
      position: 'absolute',
      right: 1,
      top: 1,
      color: 'var(--xp-soft)',
    },
  },
  general: {
    container: {
      align: 'stretch',
      gap: 6,
      p: 4,
    },
    field: {
      label: {
        color: 'var(--xp-soft)',
      },
    },
    select: {
      root: {
        colorPalette: 'gray',
        bg: 'var(--xp-input-bg)',
        color: 'var(--xp-text)',
      },
      trigger: {
        bg: 'var(--xp-input-bg)',
        color: 'var(--xp-text)',
        borderColor: 'var(--xp-line)',
      },
    },
    input: {
      bg: 'var(--xp-input-bg)',
      color: 'var(--xp-text)',
      borderColor: 'var(--xp-line)',
    },
    buttonGroup: {
      gap: 4,
      width: '100%',
    },
    button: {
      width: '50%',
      variant: 'outline' as const,
      bg: 'var(--xp-accent)',
      color: 'var(--xp-accent-ink)',
      _hover: {
        opacity: 0.9,
      },
    },
    fieldLabel: {
      fontSize: '14px',
      color: 'var(--xp-soft)',
    },
  },
  common: {
    field: {
      orientation: 'horizontal' as const,
    },
    fieldLabel: {
      fontSize: 'sm',
      color: 'var(--xp-soft)',
      whiteSpace: 'nowrap' as const,
    },
    switch: {
      size: 'md' as const,
      colorPalette: 'orange' as const,
      variant: 'solid' as const,
    },
    numberInput: {
      root: {
        pattern: '[0-9]*\\.?[0-9]*',
        inputMode: 'decimal' as const,
      },
      input: {
        bg: 'var(--xp-input-bg)',
        color: 'var(--xp-text)',
        borderColor: 'var(--xp-line)',
        _hover: {
          borderColor: 'var(--xp-line-strong)',
        },
      },
    },
    container: {
      gap: 8,
      maxW: 'sm',
      css: { '--field-label-width': '120px' },
    },
    input: {
      bg: 'var(--xp-input-bg)',
      color: 'var(--xp-text)',
      borderColor: 'var(--xp-line)',
      _hover: {
        borderColor: 'var(--xp-line-strong)',
      },
    },
  },
  live2d: {
    container: {
      gap: 8,
      maxW: 'sm',
      css: { '--field-label-width': '120px' },
    },
    emotionMap: {
      title: {
        fontWeight: 'bold',
        color: 'var(--xp-heading)',
        mb: 4,
      },
      entry: {
        mb: 2,
      },
      button: {
        colorPalette: 'orange',
        mt: 2,
      },
      deleteButton: {
        colorPalette: 'red',
      },
    },
  },
};

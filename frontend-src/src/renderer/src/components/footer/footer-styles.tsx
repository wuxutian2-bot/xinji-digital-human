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
      backgroundImage: isCollapsed
        ? 'none'
        : `linear-gradient(180deg, rgba(8, 26, 56, 0.90) 0%, rgba(5, 19, 43, 0.96) 100%), url('/ppt-assets/bg-starry.png')`,
      backgroundSize: 'cover',
      backgroundPosition: 'center bottom',
      backdropFilter: isCollapsed ? 'none' : 'blur(18px)',
      borderTop: isCollapsed ? 'none' : '2px solid rgba(60, 230, 238, 0.52)',
      boxShadow: isCollapsed ? 'none' : '0 -10px 36px rgba(3, 12, 28, 0.62)',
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
      color: '#7AE8F5',
      _hover: { color: '#FFFFFF' },
      bg: 'transparent',
      transition: 'all 0.25s cubic-bezier(0.4, 0, 0.2, 1)',
    },
    actionButton: {
      borderRadius: '12px',
      width: '54px',
      height: '66px',
      minW: '54px',
      clipPath: 'polygon(8px 0, calc(100% - 8px) 0, 100% 8px, 100% calc(100% - 8px), calc(100% - 8px) 100%, 8px 100%, 0 calc(100% - 8px), 0 8px)',
      transition: 'all 0.2s ease',
    },
    input: {
      bg: 'rgba(13, 35, 68, 0.86)',
      border: '1.5px solid rgba(72, 218, 238, 0.45)',
      boxShadow: 'inset 0 2px 8px rgba(3, 12, 28, 0.45), 0 4px 16px rgba(4, 15, 34, 0.35)',
      height: '66px',
      borderRadius: '14px',
      fontSize: '15px',
      pl: '4',
      pr: '78px',
      color: '#F2F8FF',
      _placeholder: {
        color: '#8AB6DF',
      },
      _focus: {
        border: '1.5px solid #45F0F8',
        bg: 'rgba(16, 42, 80, 0.94)',
        boxShadow: '0 0 16px rgba(60, 230, 238, 0.28)',
        outline: 'none',
      },
      resize: 'none',
      minHeight: '66px',
      maxHeight: '66px',
      py: '3.5',
      lineHeight: '1.45',
    },
    attachButton: {
      position: 'absolute',
      left: '1',
      top: '50%',
      transform: 'translateY(-50%)',
      color: '#7AE8F5',
      zIndex: 2,
      _hover: {
        bg: 'transparent',
        color: '#FFFFFF',
      },
    },
  },
  aiIndicator: {
    container: {
      bg: 'rgba(18, 48, 88, 0.88)',
      color: '#EBF6FF',
      border: '1px solid rgba(72, 218, 238, 0.5)',
      px: '13px',
      height: '32px',
      display: 'inline-flex',
      alignItems: 'center',
      justifyContent: 'center',
      gap: '7px',
      boxShadow: '0 0 14px rgba(45, 224, 238, 0.18)',
      clipPath: 'polygon(8px 0, calc(100% - 8px) 0, 100% 8px, 100% calc(100% - 8px), calc(100% - 8px) 100%, 8px 100%, 0 calc(100% - 8px), 0 8px)',
      overflow: 'hidden',
    },
    text: {
      fontSize: '12px',
      fontWeight: '600',
      letterSpacing: '0.03em',
      whiteSpace: 'nowrap',
      overflow: 'hidden',
      textOverflow: 'ellipsis',
    },
  },
};

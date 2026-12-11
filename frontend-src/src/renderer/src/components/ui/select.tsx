'use client';

import type { CollectionItem } from '@chakra-ui/react';
import { Select as ChakraSelect, Portal } from '@chakra-ui/react';
import * as React from 'react';
import { CloseButton } from './close-button';

interface SelectTriggerProps extends ChakraSelect.ControlProps {
  clearable?: boolean
}

export const SelectTrigger = React.forwardRef<
  HTMLButtonElement,
  SelectTriggerProps
>((props, ref) => {
  const { children, clearable, ...rest } = props;
  return (
    <ChakraSelect.Control {...rest}>
      <ChakraSelect.Trigger ref={ref}>{children}</ChakraSelect.Trigger>
      <ChakraSelect.IndicatorGroup>
        {clearable && <SelectClearTrigger />}
        <ChakraSelect.Indicator />
      </ChakraSelect.IndicatorGroup>
    </ChakraSelect.Control>
  );
});

const SelectClearTrigger = React.forwardRef<
  HTMLButtonElement,
  ChakraSelect.ClearTriggerProps
>((props, ref) => (
  <ChakraSelect.ClearTrigger asChild {...props} ref={ref}>
    <CloseButton
      size="xs"
      variant="plain"
      focusVisibleRing="inside"
      focusRingWidth="2px"
      pointerEvents="auto"
    />
  </ChakraSelect.ClearTrigger>
));

interface SelectContentProps extends ChakraSelect.ContentProps {
  portalled?: boolean
  portalRef?: React.RefObject<HTMLElement>
}

export const SelectContent = React.forwardRef<
  HTMLDivElement,
  SelectContentProps
>((props, ref) => {
  const { portalled = true, portalRef, ...rest } = props;
  return (
    <Portal disabled={!portalled} container={portalRef}>
      <ChakraSelect.Positioner zIndex="2000">
        <ChakraSelect.Content
          bg="var(--xp-panel-solid)"
          color="var(--xp-text)"
          border="1px solid"
          borderColor="var(--xp-line)"
          borderRadius="12px"
          boxShadow="var(--xp-glass-shadow)"
          p="1.5"
          maxH="280px"
          overflowY="auto"
          css={{
            '&::-webkit-scrollbar': { width: '5px' },
            '&::-webkit-scrollbar-track': { background: 'var(--xp-scroll-track)' },
            '&::-webkit-scrollbar-thumb': {
              background: 'var(--xp-scroll-thumb)',
              borderRadius: '999px',
            },
          }}
          {...rest}
          ref={ref}
        />
      </ChakraSelect.Positioner>
    </Portal>
  );
});

export const SelectItem = React.forwardRef<
  HTMLDivElement,
  ChakraSelect.ItemProps
>((props, ref) => {
  const { item, children, ...rest } = props;
  return (
    <ChakraSelect.Item
      key={item.value}
      item={item}
      color="var(--xp-text)"
      borderRadius="8px"
      px="2.5"
      py="2"
      cursor="pointer"
      _highlighted={{
        bg: 'var(--xp-panel-hover)',
        color: 'var(--xp-heading)',
      }}
      _selected={{
        bg: 'var(--xp-accent-soft)',
        color: 'var(--xp-accent)',
        fontWeight: '600',
      }}
      {...rest}
      ref={ref}
    >
      {children}
      <ChakraSelect.ItemIndicator color="var(--xp-accent)" />
    </ChakraSelect.Item>
  );
});

interface SelectValueTextProps
  extends Omit<ChakraSelect.ValueTextProps, 'children'> {
  children?(items: CollectionItem[]): React.ReactNode
}

export const SelectValueText = React.forwardRef<
  HTMLSpanElement,
  SelectValueTextProps
>((props, ref) => {
  const { children, ...rest } = props;
  return (
    <ChakraSelect.ValueText {...rest} ref={ref}>
      <ChakraSelect.Context>
        {(select) => {
          const items = select.selectedItems;
          if (items.length === 0) return props.placeholder;
          if (children) return children(items);
          if (items.length === 1) return select.collection.stringifyItem(items[0]);
          return `${items.length} selected`;
        }}
      </ChakraSelect.Context>
    </ChakraSelect.ValueText>
  );
});

export const SelectRoot = React.forwardRef<
  HTMLDivElement,
  ChakraSelect.RootProps
>((props, ref) => (
  <ChakraSelect.Root
    {...props}
    ref={ref}
    positioning={{ sameWidth: true, ...props.positioning }}
  >
    {props.asChild ? (
      props.children
    ) : (
      <>
        <ChakraSelect.HiddenSelect />
        {props.children}
      </>
    )}
  </ChakraSelect.Root>
)) as ChakraSelect.RootComponent;

interface SelectItemGroupProps extends ChakraSelect.ItemGroupProps {
  label: React.ReactNode
}

export const SelectItemGroup = React.forwardRef<
  HTMLDivElement,
  SelectItemGroupProps
>((props, ref) => {
  const { children, label, ...rest } = props;
  return (
    <ChakraSelect.ItemGroup {...rest} ref={ref}>
      <ChakraSelect.ItemGroupLabel>{label}</ChakraSelect.ItemGroupLabel>
      {children}
    </ChakraSelect.ItemGroup>
  );
});

export const SelectLabel = ChakraSelect.Label;
export const SelectItemText = ChakraSelect.ItemText;

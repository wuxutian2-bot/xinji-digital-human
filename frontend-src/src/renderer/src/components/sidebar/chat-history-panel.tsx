/* eslint-disable function-paren-newline */
/* eslint-disable react/jsx-one-expression-per-line */
/* eslint-disable no-trailing-spaces */
/* eslint-disable no-nested-ternary */
/* eslint-disable import/order */
/* eslint-disable import/no-extraneous-dependencies */
/* eslint-disable react/require-default-props */
import { Box, Spinner, Flex, Text, Icon } from '@chakra-ui/react';
import { sidebarStyles, chatPanelStyles } from './sidebar-styles';
import { MainContainer, ChatContainer, MessageList as ChatMessageList, Message as ChatMessage, Avatar as ChatAvatar } from '@chatscope/chat-ui-kit-react';
import '@chatscope/chat-ui-kit-styles/dist/default/styles.min.css';
import { useChatHistory } from '@/context/chat-history-context';
import { Global } from '@emotion/react';
import { useConfig } from '@/context/character-config-context';
import { useWebSocket } from '@/context/websocket-context';
import { FaTools, FaCheck, FaTimes } from 'react-icons/fa';
import { useTranslation } from 'react-i18next';
import { ReplyControls } from '@/components/companion/companion-controls';
import { useCompanion } from '@/components/companion/companion-context';

function EmptySanctuaryGuide(): JSX.Element {
  const { t } = useTranslation();
  const { mode, selectMode, show } = useCompanion();
  return (
    <div className="xj xj-sanctuary-empty">
      <div className="xj-sanctuary-card">
        <img
          className="xj-sanctuary-watermark"
          src="/ppt-assets/headphones.png"
          alt=""
          aria-hidden="true"
        />
        <div className="xj-sanctuary-top">
          <div className="xj-sanctuary-top-copy">
            <span className="xj-sanctuary-tag">
              <img src="/ppt-assets/shield.png" alt="" aria-hidden="true" />
              四项原创增量 · 让陪伴有记忆、有分寸
            </span>
            <h3>持续支持，记住经历也听懂当下</h3>
            <p>
              不必整理好情绪才开口。六角色智能体协同仲裁，优先尊重你此刻的诉求：
            </p>
          </div>
          <img
            className="xj-sanctuary-hero-chibi"
            src="/ppt-assets/chibi-wand.png"
            alt=""
            aria-hidden="true"
          />
        </div>
        <div className="xj-sanctuary-pillars">
          <button
            type="button"
            aria-pressed={mode === 'listen'}
            onClick={() => selectMode(mode === 'listen' ? null : 'listen')}
          >
            <img src="/ppt-assets/chibi-wink.png" alt="" aria-hidden="true" />
            <div className="xj-pillar-text">
              <strong>01 | 先听我说 · 支持性倾听</strong>
              <span>Calm 柔和语调 · 专注倾听不急着给建议</span>
            </div>
          </button>
          <button
            type="button"
            aria-pressed={mode === 'clarify'}
            onClick={() => selectMode(mode === 'clarify' ? null : 'clarify')}
          >
            <img src="/ppt-assets/chibi-book.png" alt="" aria-hidden="true" />
            <div className="xj-pillar-text">
              <strong>02 | 帮我梳理 · 反映与澄清</strong>
              <span>Warm 共情语调 · 结合跨日记忆理清脉络</span>
            </div>
          </button>
          <button
            type="button"
            aria-pressed={mode === 'solve'}
            onClick={() => selectMode(mode === 'solve' ? null : 'solve')}
          >
            <img src="/ppt-assets/chibi-checklist.png" alt="" aria-hidden="true" />
            <div className="xj-pillar-text">
              <strong>03 | 一起想办法 · 共同解决问题</strong>
              <span>Warm 稳定语调 · 拆解并保存微小小步骤</span>
            </div>
          </button>
        </div>
        <div className="xj-sanctuary-prompts">
          <small>
            <img src="/ppt-assets/crystal-ball.png" alt="" aria-hidden="true" />
            同一个人，不同诉求，需要不同的回应（示例输入）：
          </small>
          <ul>
            <li>“这周事情堆在一起有点累，先别给建议，我想先说说。”</li>
            <li>“现在可以给我一些建议了，明天怎么迈出第一小步？”</li>
          </ul>
        </div>
        <div className="xj-sanctuary-footer">
          <span>{t('sidebar.noMessages')}</span>
          <button type="button" className="xj-text-button" onClick={() => show('trend')}>
            查看跨日记忆与六角色仲裁 ›
          </button>
        </div>
      </div>
    </div>
  );
}

function ChatHistoryPanel(): JSX.Element {
  const { messages } = useChatHistory();
  const { confName } = useConfig();
  const { baseUrl } = useWebSocket();
  const userName = '我';

  const validMessages = messages.filter(
    (msg) =>
      msg.content ||
      (msg.type === 'tool_call_status' && msg.status === 'running') ||
      (msg.type === 'tool_call_status' && msg.status === 'completed') ||
      (msg.type === 'tool_call_status' && msg.status === 'error'),
  );
  const latestQuestion = [...validMessages].reverse().find((msg) => msg.role === 'human');

  return (
    <Box h="full" overflow="hidden" bg="transparent">
      <Global styles={chatPanelStyles} />
      <MainContainer>
        <ChatContainer>
          <ChatMessageList>
            {validMessages.length === 0 ? (
              <EmptySanctuaryGuide />
            ) : (
              validMessages.map((msg, index) => {
                if (msg.type === 'tool_call_status') {
                  return (
                    <Flex
                      key={msg.id}
                      {...sidebarStyles.toolCallIndicator.container}
                      alignItems="center"
                    >
                      <Icon
                        as={FaTools}
                        {...sidebarStyles.toolCallIndicator.icon}
                      />
                      <Text {...sidebarStyles.toolCallIndicator.text}>
                        {msg.status === 'running'
                          ? `${msg.name} is using tool ${msg.tool_name}`
                          : `${msg.name} used tool ${msg.tool_name}`}
                      </Text>
                      {msg.status === 'running' && (
                        <Spinner
                          size="xs"
                          color={sidebarStyles.toolCallIndicator.spinner.color}
                          ml={sidebarStyles.toolCallIndicator.spinner.ml}
                        />
                      )}
                      {msg.status === 'completed' && (
                        <Icon
                          as={FaCheck}
                          {...sidebarStyles.toolCallIndicator.completedIcon}
                        />
                      )}
                      {msg.status === 'error' && (
                        <Icon
                          as={FaTimes}
                          {...sidebarStyles.toolCallIndicator.errorIcon}
                        />
                      )}
                    </Flex>
                  );
                }
                return (
                  <ChatMessage
                    key={msg.id}
                    model={{
                      message: msg.content,
                      sentTime: msg.timestamp,
                      sender:
                        msg.role === 'ai'
                          ? msg.name || confName || '心迹'
                          : userName,
                      direction: msg.role === 'ai' ? 'incoming' : 'outgoing',
                      position: 'single',
                    }}
                    avatarPosition={msg.role === 'ai' ? 'tl' : 'tr'}
                    avatarSpacer={false}
                  >
                    <ChatAvatar>
                      {msg.role === 'ai' ? (
                        msg.avatar ? (
                          <img
                            src={`${baseUrl}/avatars/${msg.avatar}`}
                            alt="avatar"
                            style={{
                              width: '100%',
                              height: '100%',
                              borderRadius: '50%',
                            }}
                            onError={(e) => {
                              const target = e.target as HTMLImageElement;
                              target.src = '/ppt-assets/chibi-wink.png';
                            }}
                          />
                        ) : (
                          <img
                            src="/ppt-assets/chibi-wink.png"
                            alt="心迹"
                            style={{ width: '100%', height: '100%', borderRadius: '50%' }}
                          />
                        )
                      ) : (
                        userName[0].toUpperCase()
                      )}
                    </ChatAvatar>
                    {msg.role === 'ai' && (
                      <ChatMessage.Footer>
                        <ReplyControls
                          turnId={msg.turn_id}
                          answer={msg.content}
                          latestQuestion={index === validMessages.length - 1 ? latestQuestion?.content : undefined}
                        />
                      </ChatMessage.Footer>
                    )}
                  </ChatMessage>
                );
              })
            )}
          </ChatMessageList>
        </ChatContainer>
      </MainContainer>
    </Box>
  );
}

export default ChatHistoryPanel;

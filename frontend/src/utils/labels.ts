import type {
  BuildState,
  FailureReason,
  FeedbackIssue,
  LocationKind,
  ModelKind,
  RefusalReason,
  RelationKind,
  RevisionState,
  Role,
  SearchMode,
  Strategy,
  ValidityState,
} from '../types/api';

export const ROLE_LABELS: Record<Role, string> = {
  employee: 'Сотрудник',
  editor: 'Редактор БЗ',
  admin: 'Администратор',
};

export const MODE_LABELS: Record<SearchMode, string> = {
  hybrid: 'Гибридный (BM25 + Dense)',
  bm25: 'Лексический (BM25)',
  dense: 'Векторный (Dense)',
  hybrid_rerank: 'Гибридный + реранкер',
};

export const STRATEGY_META: Record<Strategy, { label: string; desc: string }> = {
  fixed_size: {
    label: 'fixed_size',
    desc: 'Скользящее окно фиксированного размера с заданным перекрытием',
  },
  recursive_sentence: {
    label: 'recursive_sentence',
    desc: 'Рекурсивное разбиение по абзацам, затем по предложениям',
  },
  heading_aware: {
    label: 'heading_aware',
    desc: 'Учёт структуры заголовков и границ разделов документа',
  },
  parent_child: {
    label: 'parent_child',
    desc: 'Поиск по дочерним окнам, подача в контекст родительского блока',
  },
};

export const REVISION_STATE_LABELS: Record<RevisionState, string> = {
  draft: 'Черновик',
  published: 'Опубликована',
  archived: 'В архиве',
  cancelled: 'Отменена',
};

export const VALIDITY_LABELS: Record<ValidityState, string> = {
  draft: 'Черновик',
  future: 'Будущая',
  active: 'Действует',
  expired: 'Истекла',
  cancelled: 'Отменена',
  archived: 'Архивная',
};

export const RELATION_KIND_LABELS: Record<RelationKind, string> = {
  supplements: 'Дополняет',
  restricts: 'Ограничивает',
  supersedes: 'Отменяет / заменяет',
};

export const BUILD_STATE_LABELS: Record<BuildState, string> = {
  queued: 'В очереди',
  running: 'Выполняется',
  active: 'Активна',
  retired: 'Устарела',
  failed: 'Ошибка',
};

export const MODEL_KIND_LABELS: Record<ModelKind, string> = {
  embedding: 'Эмбеддинги',
  generation: 'Генерация',
  reranker: 'Реранкер',
};

export const ISSUE_LABELS: Record<FeedbackIssue, string> = {
  incomplete: 'Неполный ответ (пробел БЗ)',
  incorrect: 'Неверный или искажённый ответ',
  outdated: 'Устаревшие сведения',
  citation: 'Проблема с цитатой или ссылкой',
  other: 'Другая причина',
};

export const REFUSAL_META: Record<RefusalReason, { title: string; detail: string }> = {
  insufficient: {
    title: 'Недостаточно данных в базе знаний',
    detail: 'В доступных действующих редакциях для выбранного контекста не найдено подтверждённых оснований для ответа.',
  },
  conflict: {
    title: 'Обнаружено противоречие в источниках',
    detail: 'Найденные редакции содержат несовместимые требования; совет не выдан во избежание ошибки.',
  },
  invalid_citation: {
    title: 'Не пройдена проверка цитат',
    detail: 'Сформированный ответ не прошёл строгую сверку опор с текстом исходных редакций и был отклонён.',
  },
  context_limit: {
    title: 'Превышен лимит контекста модели',
    detail: 'Обязательные основания и ограничения не поместились в допустимое окно контекста.',
  },
  blocked: {
    title: 'Доступ ограничен обязательным документом',
    detail: 'К найденному основанию привязано обязательное ограничение, к которому у учётной записи нет доступа.',
  },
};

export const FAILURE_META: Record<FailureReason, { title: string; detail: string }> = {
  model_unavailable: {
    title: 'Модель LM Studio недоступна',
    detail: 'Локальная служба генерации, эмбеддингов или реранкера не отвечает. Проверьте запуск LM Studio и загруженные модели.',
  },
  index_unavailable: {
    title: 'Индекс коллекции недоступен или не актуален',
    detail: 'Для выбранной коллекции отсутствует активная сборка индекса либо требуется переиндексация после публикации редакций.',
  },
  timeout: {
    title: 'Превышено время ожидания ответа',
    detail: 'Локальная модель не успела сформировать ответ в отведённый лимит времени.',
  },
  internal: {
    title: 'Внутренняя техническая ошибка',
    detail: 'При обработке запроса произошёл сбой на сервере. Повторите попытку или обратитесь к администратору.',
  },
};

export const LOCATION_LABELS: Record<LocationKind, string> = {
  page: 'стр.',
  paragraph: 'абз.',
};

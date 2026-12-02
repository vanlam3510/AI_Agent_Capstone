-- Run this once in Supabase Dashboard -> SQL Editor.
-- Authentication users are managed by Supabase Auth.

create extension if not exists pgcrypto;

create table if not exists public.conversations (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    title text not null default 'New conversation' check (char_length(title) between 1 and 120),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists public.chat_messages (
    id bigint generated always as identity primary key,
    conversation_id uuid not null references public.conversations(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    role text not null check (role in ('user', 'assistant')),
    content text not null check (char_length(content) between 1 and 20000),
    created_at timestamptz not null default now()
);

create index if not exists conversations_user_updated_idx
    on public.conversations (user_id, updated_at desc);
create index if not exists chat_messages_conversation_created_idx
    on public.chat_messages (conversation_id, created_at, id);

alter table public.conversations enable row level security;
alter table public.chat_messages enable row level security;

drop policy if exists "Users read own conversations" on public.conversations;
create policy "Users read own conversations"
    on public.conversations for select
    using (auth.uid() = user_id);

drop policy if exists "Users create own conversations" on public.conversations;
create policy "Users create own conversations"
    on public.conversations for insert
    with check (auth.uid() = user_id);

drop policy if exists "Users update own conversations" on public.conversations;
create policy "Users update own conversations"
    on public.conversations for update
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "Users delete own conversations" on public.conversations;
create policy "Users delete own conversations"
    on public.conversations for delete
    using (auth.uid() = user_id);

drop policy if exists "Users read own messages" on public.chat_messages;
create policy "Users read own messages"
    on public.chat_messages for select
    using (
        auth.uid() = user_id
        and exists (
            select 1 from public.conversations c
            where c.id = conversation_id and c.user_id = auth.uid()
        )
    );

drop policy if exists "Users create own messages" on public.chat_messages;
create policy "Users create own messages"
    on public.chat_messages for insert
    with check (
        auth.uid() = user_id
        and exists (
            select 1 from public.conversations c
            where c.id = conversation_id and c.user_id = auth.uid()
        )
    );

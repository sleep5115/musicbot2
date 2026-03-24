import discord
from discord import app_commands
from discord.ext import commands
import yt_dlp
import asyncio
import json
import os
import random
from dotenv import load_dotenv # 패키지 임포트

# 1. .env 파일 로드
load_dotenv()

# 2. 환경변수에서 토큰 가져오기
TOKEN = os.getenv('DISCORD_TOKEN')

# 토큰이 없으면 경고
if not TOKEN:
    print("오류: .env 파일을 찾을 수 없거나 DISCORD_TOKEN이 없습니다.")
    exit()

# 유튜브 옵션 (제목 누락 방지 설정 유지)
YTDL_OPTIONS = {
    'format': 'bestaudio/best',
    'noplaylist': False,
    'extract_flat': 'in_playlist',
    'nocheckcertificate': True,
    'ignoreerrors': True,
    'logtostderr': False,
    'quiet': True,
    'no_warnings': True,
    'default_search': 'auto',
    'source_address': '0.0.0.0',
    # user_agent 줄은 삭제했습니다.
    'extractor_args': {'youtube': ['client=android,ios']},
}

FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn'
}

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

SETTINGS_FILE = "volume_settings.json"

class MusicBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.queue = []
        self.current_volume = self.load_volume()
        self.current_channel = None

    def load_volume(self):
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, "r") as f:
                    data = json.load(f)
                    return data.get("volume", 0.5)
            except:
                return 0.5
        return 0.5

    def save_volume(self, volume):
        with open(SETTINGS_FILE, "w") as f:
            json.dump({"volume": volume}, f)

    @commands.Cog.listener()
    async def on_ready(self):
        await self.bot.tree.sync()
        print(f'{self.bot.user} 로 로그인 성공!')

    async def play_next(self, guild):
        if len(self.queue) > 0:
            original_url, stored_title = self.queue.pop(0)
            voice_client = guild.voice_client

            if not voice_client: return

            try:
                loop = asyncio.get_event_loop()
                data = await loop.run_in_executor(None, lambda: yt_dlp.YoutubeDL(YTDL_OPTIONS).extract_info(original_url, download=False))

                # 기계용 스트리밍 주소
                stream_url = data['url']

                # 제목 안전장치
                if stored_title == "제목 없음":
                    stored_title = data.get('title', '알 수 없는 제목')

                source = discord.FFmpegPCMAudio(stream_url, **FFMPEG_OPTIONS)
                source = discord.PCMVolumeTransformer(source, volume=self.current_volume)

                def after_play(e):
                    if e: print(f"재생 에러: {e}")
                    asyncio.run_coroutine_threadsafe(self.play_next(guild), self.bot.loop)

                voice_client.play(source, after=after_play)

                # 채팅창에는 원본 주소 표시
                if self.current_channel:
                    await self.current_channel.send(
                        f"---- **현재곡** ----\n"
                        f"🎵 **제목** : {stored_title}\n"
                        f"🔗 **URL** : {original_url}\n"
                        f"------------------"
                    )

            except Exception as e:
                print(f"재생 오류(스킵됨): {e}")
                if self.current_channel:
                    await self.current_channel.send(f"❌ 재생 오류로 스킵됨: {stored_title}")
                await self.play_next(guild)
        else:
            if self.current_channel:
                await self.current_channel.send("✅ 대기열의 모든 노래가 끝났습니다.")

    @commands.command(name="동기화")
    async def sync(self, ctx):
        await self.bot.tree.sync()
        await ctx.send("✅ 동기화 완료.")

    @app_commands.command(name="재생", description="노래를 재생합니다. (갯수: 입력 안 하면 기본 10곡. 0 입력 시 전체 추가)")
    async def play(self, interaction: discord.Interaction, 검색어: str, 갯수: int = 10):
        await interaction.response.defer()
        self.current_channel = interaction.channel

        if not interaction.user.voice:
            await interaction.followup.send("먼저 음성 채널에 들어가주세요!")
            return

        channel = interaction.user.voice.channel
        voice_client = interaction.guild.voice_client

        if voice_client:
            if voice_client.channel.id != channel.id:
                await voice_client.move_to(channel)
        else:
            voice_client = await channel.connect()

        try:
            with yt_dlp.YoutubeDL(YTDL_OPTIONS) as ydl:
                target = 검색어 if "http" in 검색어 else f"ytsearch:{검색어}"
                info = ydl.extract_info(target, download=False)

                added_count = 0
                first_title = ""

                if 'entries' in info:
                    if "ytsearch:" in target:
                        if len(info['entries']) > 0:
                            first = info['entries'][0]
                            safe_title = first.get('title', '제목 없음')

                            safe_url = first.get('webpage_url')
                            if not safe_url:
                                safe_url = first.get('url', '')

                            if safe_url:
                                self.queue.append((safe_url, safe_title))
                                first_title = safe_title
                                added_count = 1
                    else:
                        entries = info['entries']
                        if 갯수 > 0:
                            entries = entries[:갯수]

                        for entry in entries:
                            if entry:
                                safe_title = entry.get('title', '제목 없음')
                                safe_url = entry.get('url', '')
                                if safe_url:
                                    self.queue.append((safe_url, safe_title))
                                    added_count += 1
                        first_title = f"재생목록 중 {added_count}곡"
                else:
                    safe_title = info.get('title', '제목 없음')
                    safe_url = info.get('webpage_url')
                    if not safe_url:
                        safe_url = info.get('url', '')

                    if safe_url:
                        self.queue.append((safe_url, safe_title))
                        first_title = safe_title
                        added_count = 1

                if added_count > 1:
                    await interaction.followup.send(f"📜 **{added_count}곡**을 대기열에 추가했습니다! (현재 대기: {len(self.queue)}곡)")
                elif added_count == 1:
                    await interaction.followup.send(f"🎵 **{first_title}** 추가됨! (현재 대기: {len(self.queue)}곡)")
                else:
                    await interaction.followup.send("❌ 추가할 곡을 찾지 못했습니다.")

                if not voice_client.is_playing() and len(self.queue) > 0:
                    await self.play_next(interaction.guild)

        except Exception as e:
            await interaction.followup.send(f"오류: {e}")

    @app_commands.command(name="볼륨", description="볼륨 조절 (0~100)")
    async def volume(self, interaction: discord.Interaction, 크기: int):
        vol = max(0, min(100, 크기))
        self.current_volume = vol / 100
        self.save_volume(self.current_volume)

        voice_client = interaction.guild.voice_client
        if voice_client and voice_client.source:
            voice_client.source.volume = self.current_volume

        await interaction.response.send_message(f"💾 볼륨 **{vol}%** 저장됨.")

    @app_commands.command(name="스킵", description="다음 곡으로 넘깁니다.")
    async def skip(self, interaction: discord.Interaction):
        if interaction.guild.voice_client and interaction.guild.voice_client.is_playing():
            interaction.guild.voice_client.stop()
            await interaction.response.send_message("⏭️ 스킵!")
        else:
            await interaction.response.send_message("재생 중 아님.")

    @app_commands.command(name="정지", description="끄고 나갑니다 (대기열 삭제됨).")
    async def stop(self, interaction: discord.Interaction):
        self.queue.clear()
        if interaction.guild.voice_client:
            await interaction.guild.voice_client.disconnect()
            await interaction.response.send_message("👋 퇴장.")

    @app_commands.command(name="대기열", description="현재 대기 중인 노래 목록을 보여줍니다.")
    async def show_queue(self, interaction: discord.Interaction):
        if not self.queue:
            await interaction.response.send_message("📭 대기열이 비어있습니다.")
            return

        display_list = self.queue[:10]
        msg = "**📜 현재 대기열 (상위 10곡):**\n"
        for i, (url, title) in enumerate(display_list, 1):
            msg += f"{i}. {title}\n"

        if len(self.queue) > 10:
            msg += f"...외 {len(self.queue) - 10}곡 더 있음"

        await interaction.response.send_message(msg)

    @app_commands.command(name="대기열삭제", description="현재 재생 중인 곡을 제외하고 대기열을 비웁니다.")
    async def clear_queue(self, interaction: discord.Interaction):
        self.queue.clear()
        await interaction.response.send_message("🗑️ 대기열을 모두 비웠습니다!")

    @app_commands.command(name="셔플", description="대기열의 순서를 무작위로 섞습니다.")
    async def shuffle(self, interaction: discord.Interaction):
        if not self.queue:
            await interaction.response.send_message("섞을 노래가 없어요.")
            return
        random.shuffle(self.queue)
        await interaction.response.send_message("🔀 대기열을 마구잡이로 섞었습니다!")

async def main():
    async with bot:
        await bot.add_cog(MusicBot(bot))
        await bot.start(TOKEN)

if __name__ == '__main__':
    asyncio.run(main())
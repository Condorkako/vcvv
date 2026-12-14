import io
import os
import asyncio

import discord
from discord import app_commands
from discord.ext import commands

# ═══════════════════════════════════════════════════════
#                     CONFIGURATION
# ═══════════════════════════════════════════════════════
TOKEN = "MTU4MjEwODg2OTQ5OTI5Mzc5OQ.GD3WZH.YaTcDyq_ScAJDYTc2UTE-CGzbC8Q1ANnsPUMPM"

STAFF_ROLE_ID = 1580941423816212560      # ID du rôle staff qui voit les tickets
CATEGORY_ID = 1580689076254671020        # ID de la catégorie où les tickets sont créés (0 = aucune)
LOG_CHANNEL_ID = 1580943485442461736     # ID du salon de logs/transcripts (0 = désactivé)

COLOR_MAIN = 0x5865F2
COLOR_SUCCESS = 0x57F287
COLOR_DANGER = 0xED4245
FOOTER_TEXT = "Erudit • Support"

# Bannière affichée au milieu du panel et des tickets
# (mets l'image "banner.jpg" dans le même dossier que erudit.py)
BANNER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "banner.jpg")

# Options du menu (description max 100 caractères, limite de Discord)
TICKET_TYPES = {
    "gs": {
        "label": "Gestion Staff", "prefix": "gs", "emoji": "🛡️",
        "description": "Ouvrir un ticket GS afin d'intégrer l'équipe staff ou de rankup.",
    },
    "gap": {
        "label": "Gestion Abus", "prefix": "gap", "emoji": "🚨",
        "description": "Ouvrir un ticket GAP afin de signaler un abus, déposer une plainte ou signaler un staff/membre.",
    },
    "go": {
        "label": "Gestion Owner", "prefix": "go", "emoji": "👑",
        "description": "Ouvrir un ticket GO afin de contactez un owner pour contribuer ou faire des gw ou autre demande",
    },
    "dmall": {
        "label": "Dmall", "prefix": "dmall", "emoji": "💸",
        "description": "Tu veux dmall ton compte et être payé ouvre le ticket",
    },
    "decale": {
        "label": "Décale", "prefix": "decale", "emoji": "🔄",
        "description": "Tu veux décale de projet en décalant tes perm d'un autre serveur pour venir sur erudit",
    },
    "staff": {
        "label": "Staff", "prefix": "staff", "emoji": "💼",
        "description": "Tu souhaite grab pour nous et être payé pour le travail que tu fais",
    },
}


# ═══════════════════════════════════════════════════════
#                        BOT
# ═══════════════════════════════════════════════════════
class Erudit(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        # Vues persistantes : les boutons marchent encore après un redémarrage
        self.add_view(OpenTicketView())
        self.add_view(TicketControlView())
        await self.tree.sync()

    async def on_ready(self):
        await self.change_presence(
            activity=discord.Activity(type=discord.ActivityType.watching, name="vos tickets 🎫")
        )
        print(f"✅ Erudit est connecté en tant que {self.user}")


bot = Erudit()


# ═══════════════════════════════════════════════════════
#                       OUTILS
# ═══════════════════════════════════════════════════════
def apply_banner(embed: discord.Embed):
    """Ajoute la bannière à l'embed. Retourne le fichier à envoyer (ou None)."""
    if os.path.exists(BANNER_PATH):
        embed.set_image(url="attachment://banner.jpg")
        return discord.File(BANNER_PATH, filename="banner.jpg")
    return None


def is_staff(member: discord.Member) -> bool:
    return member.guild_permissions.administrator or any(
        r.id == STAFF_ROLE_ID for r in member.roles
    )


def ticket_owner_id(channel: discord.TextChannel):
    """Le topic du salon contient l'ID du créateur : 'ticket:123456'."""
    if channel.topic and channel.topic.startswith("ticket:"):
        return int(channel.topic.split(":")[1])
    return None


async def send_transcript(guild: discord.Guild, channel: discord.TextChannel, closed_by: discord.Member):
    if not LOG_CHANNEL_ID:
        return
    log_channel = guild.get_channel(LOG_CHANNEL_ID)
    if not log_channel:
        return

    lines = []
    async for msg in channel.history(limit=None, oldest_first=True):
        time = msg.created_at.strftime("%d/%m/%Y %H:%M")
        content = msg.content or "[embed / fichier]"
        lines.append(f"[{time}] {msg.author} : {content}")

    file = discord.File(
        io.BytesIO("\n".join(lines).encode("utf-8")),
        filename=f"transcript-{channel.name}.txt",
    )
    embed = discord.Embed(title="📁 Ticket fermé", color=COLOR_DANGER, timestamp=discord.utils.utcnow())
    embed.add_field(name="Salon", value=channel.name, inline=True)
    embed.add_field(name="Fermé par", value=closed_by.mention, inline=True)
    await log_channel.send(embed=embed, file=file)


# ═══════════════════════════════════════════════════════
#               BOUTONS DANS LE TICKET
# ═══════════════════════════════════════════════════════
class ConfirmCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=30)

    @discord.ui.button(label="Confirmer", style=discord.ButtonStyle.danger, emoji="✅")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(
            description="🔒 Ce ticket sera supprimé dans **5 secondes**...",
            color=COLOR_DANGER,
        )
        await interaction.response.edit_message(embed=embed, view=None)
        await send_transcript(interaction.guild, interaction.channel, interaction.user)
        await asyncio.sleep(5)
        await interaction.channel.delete(reason=f"Ticket fermé par {interaction.user}")

    @discord.ui.button(label="Annuler", style=discord.ButtonStyle.secondary, emoji="✖️")
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(
            content="Fermeture annulée.", embed=None, view=None
        )


class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Fermer le ticket", style=discord.ButtonStyle.danger,
                       emoji="🔒", custom_id="erudit:close_ticket")
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button):
        owner_id = ticket_owner_id(interaction.channel)
        if interaction.user.id != owner_id and not is_staff(interaction.user):
            return await interaction.response.send_message(
                "❌ Tu ne peux pas fermer ce ticket.", ephemeral=True
            )
        embed = discord.Embed(
            title="Fermer le ticket ?",
            description="Es-tu sûr de vouloir fermer ce ticket ?",
            color=COLOR_DANGER,
        )
        await interaction.response.send_message(embed=embed, view=ConfirmCloseView(), ephemeral=True)

    @discord.ui.button(label="Prendre en charge", style=discord.ButtonStyle.success,
                       emoji="🙋", custom_id="erudit:claim_ticket")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_staff(interaction.user):
            return await interaction.response.send_message(
                "❌ Seul le staff peut prendre en charge un ticket.", ephemeral=True
            )
        button.disabled = True
        button.label = f"Pris en charge par {interaction.user.display_name}"
        await interaction.response.edit_message(view=self)
        embed = discord.Embed(
            description=f"✅ {interaction.user.mention} a pris ton ticket en charge !",
            color=COLOR_SUCCESS,
        )
        await interaction.channel.send(embed=embed)


# ═══════════════════════════════════════════════════════
#              CRÉATION DU TICKET (salon privé)
# ═══════════════════════════════════════════════════════
async def create_ticket(interaction: discord.Interaction, ticket_type: str):
    await interaction.response.defer(ephemeral=True)

    guild = interaction.guild
    user = interaction.user
    t = TICKET_TYPES[ticket_type]

    # Empêche d'ouvrir plusieurs tickets de la même catégorie
    for channel in guild.text_channels:
        if channel.topic == f"ticket:{user.id}:{ticket_type}":
            return await interaction.followup.send(
                f"❌ Tu as déjà un ticket ouvert : {channel.mention}", ephemeral=True
            )

    staff_role = guild.get_role(STAFF_ROLE_ID)
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        user: discord.PermissionOverwrite(
            view_channel=True, send_messages=True,
            read_message_history=True, attach_files=True,
        ),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, manage_channels=True,
        ),
    }
    if staff_role:
        overwrites[staff_role] = discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True,
        )

    category = guild.get_channel(CATEGORY_ID) if CATEGORY_ID else None
    channel = await guild.create_text_channel(
        name=f"{t['prefix']}-{user.name}",
        category=category,
        topic=f"ticket:{user.id}:{ticket_type}",
        overwrites=overwrites,
        reason=f"Ticket {t['label']} ouvert par {user}",
    )

    embed = discord.Embed(
        title=f"{t['emoji']} Ticket • {t['label']}",
        description=(
            f"Salut {user.mention} 👋\n"
            "Merci d'avoir ouvert un ticket, un membre du staff va te répondre "
            "dès que possible.\n\n"
            "📝 Explique ta demande ici en détail en attendant."
        ),
        color=COLOR_MAIN,
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="📂 Catégorie", value=f"{t['emoji']} {t['label']}", inline=True)
    embed.add_field(name="👤 Ouvert par", value=user.mention, inline=True)
    embed.add_field(name="🕐 Statut", value="🟡 En attente d'un staff", inline=True)
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.set_footer(text=FOOTER_TEXT, icon_url=guild.me.display_avatar.url)

    mention = staff_role.mention if staff_role else ""
    banner = apply_banner(embed)
    kwargs = {"file": banner} if banner else {}
    msg = await channel.send(
        content=f"{user.mention} {mention}", embed=embed, view=TicketControlView(), **kwargs
    )
    try:
        await msg.pin()
    except discord.HTTPException:
        pass

    await interaction.followup.send(
        f"✅ Ton ticket a été créé : {channel.mention}", ephemeral=True
    )


# ═══════════════════════════════════════════════════════
#             BOUTON "OUVRIR UN TICKET" (panel)
# ═══════════════════════════════════════════════════════
class TicketSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(
                label=t["label"], value=key, description=t["description"], emoji=t["emoji"]
            )
            for key, t in TICKET_TYPES.items()
        ]
        super().__init__(
            placeholder="Choisir l'option",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="erudit:ticket_select",
        )

    async def callback(self, interaction: discord.Interaction):
        await create_ticket(interaction, self.values[0])
        # Remet le menu à zéro pour pouvoir re-choisir la même option
        try:
            await interaction.message.edit(view=OpenTicketView())
        except discord.HTTPException:
            pass


class OpenTicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketSelect())


# ═══════════════════════════════════════════════════════
#                  COMMANDE /ticket-panel
# ═══════════════════════════════════════════════════════
@bot.tree.command(name="ticket-panel", description="Envoie le panel pour ouvrir des tickets")
@app_commands.default_permissions(administrator=True)
async def ticket_panel(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🎫 Support • Besoin d'aide ?",
        description=(
            "Tu as une **question**, un **problème** ou une **demande** ?\n\n"
            "Ouvre le menu ci-dessous et **choisis l'option** qui correspond à ta demande.\n"
            "Un salon privé sera créé pour que le staff puisse t'aider. 💬\n\n"
            "⚠️ *Merci de ne pas abuser du système de tickets.*"
        ),
        color=COLOR_MAIN,
    )
    embed.set_thumbnail(url=bot.user.display_avatar.url)
    embed.set_footer(text=FOOTER_TEXT, icon_url=bot.user.display_avatar.url)

    banner = apply_banner(embed)
    kwargs = {"file": banner} if banner else {}
    await interaction.channel.send(embed=embed, view=OpenTicketView(), **kwargs)
    await interaction.response.send_message("✅ Panel envoyé !", ephemeral=True)


bot.run(TOKEN)

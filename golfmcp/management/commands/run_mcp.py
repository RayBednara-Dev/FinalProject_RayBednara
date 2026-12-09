"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

`python manage.py run_mcp` starts the Golf Buddies MCP server on stdio for
Claude. Claude starts it itself once it's registered (see the profile page or
README.md); there's no need to run it by hand.

stdout carries the MCP protocol, so this command writes nothing there: status
messages go to stderr, which Claude keeps as the server's log.
"""
import os

from django.core.management.base import BaseCommand
from mcp.server.fastmcp.utilities.logging import configure_logging

from accounts.mcp_tokens import user_for_token
from golfmcp.server import TOKEN_ENV, mcp


class Command(BaseCommand):
    help = f'Run the Golf Buddies MCP server on stdio. {TOKEN_ENV} must hold a token from your profile page.'
    requires_system_checks = []     # keep start-up quick; `manage.py check` covers them

    def handle(self, *args, **options):
        user = user_for_token(os.environ.get(TOKEN_ENV, ''), touch=False)
        if user is None:
            self.stderr.write(
                f'Golf Buddies MCP: {TOKEN_ENV} is missing or no longer valid. The server will start, '
                'but every tool will say how to connect. Make a token on the profile page.'
            )
        else:
            self.stderr.write(f'Golf Buddies MCP: acting as {user.username}.')
        configure_logging(mcp.settings.log_level)     # to stderr, never stdout
        mcp.run(transport='stdio')

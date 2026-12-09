"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

The MCP server itself: tools are listed, the token picks the user, calls go
through FastMCP's async tool path (sync_to_async into Django), and problems
come back as {"error": ...} instead of crashing. Also the run_mcp command.
"""
import json
import os
from io import StringIO
from unittest import mock

from asgiref.sync import async_to_sync
from django.core.management import call_command
from django.test import TestCase

from accounts.mcp_tokens import issue_token, revoke_token
from games.models import HoleScore
from games.tests.helpers import make_game, make_user
from golfmcp.server import TOKEN_ENV, mcp

EXPECTED_TOOLS = {
    'whoami', 'search_courses', 'get_course', 'list_favorite_courses', 'pick_random_course',
    'list_formats', 'create_game', 'list_my_games', 'get_game', 'get_hole', 'enter_hole_scores',
    'enter_scorecard', 'record_hole_decision', 'get_leaderboard', 'finish_game',
    'get_my_stats', 'link_guest',
}


def call(name, **arguments):
    """Call a tool the way an MCP client does and return its JSON result."""
    result = async_to_sync(mcp.call_tool)(name, arguments)
    if isinstance(result, tuple):         # (content, structured content) in some mcp versions
        result = result[0]
    return json.loads(result[0].text)


class ServerTests(TestCase):
    def setUp(self):
        self.ray = make_user('ray', '12.0', first_name='Ray')
        self.token = issue_token(self.ray)
        patcher = mock.patch.dict(os.environ, {TOKEN_ENV: self.token})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_tool_is_listed_with_a_description(self):
        listed = async_to_sync(mcp.list_tools)()
        self.assertEqual({tool.name for tool in listed}, EXPECTED_TOOLS)
        for tool in listed:
            with self.subTest(tool=tool.name):
                self.assertGreater(len(tool.description), 40)
        create = next(tool for tool in listed if tool.name == 'create_game')
        self.assertEqual(set(create.inputSchema['required']), {'course_id', 'tee_id', 'players', 'formats'})

    def test_token_picks_the_user(self):
        self.assertEqual(call('whoami')['username'], 'ray')

    def test_scores_go_in_through_the_async_path(self):
        game = make_game(self.ray, [self.ray, 'Mike'])
        result = call('enter_hole_scores', game_id=game.pk, hole_number=1, scores={'Ray': 4, 'Mike': '5'})
        self.assertEqual(result['saved'], 2)
        self.assertEqual(HoleScore.objects.filter(player__game=game).count(), 2)
        board = call('get_leaderboard', game_id=game.pk)
        self.assertIn('Ray leads', board['leaderboards'][0]['summary'])

    def test_problems_come_back_as_errors(self):
        self.assertIn('no game 999', call('get_game', game_id=999)['error'])
        many = call('create_game', course_id=999, tee_id=1, players=[{'player': 'Mike'}], formats=[{'key': 'x'}])
        self.assertIn('no saved course 999', many['error'])

    def test_several_problems_are_listed(self):
        game = make_game(self.ray, [self.ray])
        result = call('enter_hole_scores', game_id=game.pk, hole_number=1, scores={'Tiger': 4, 'Phil': 3})
        self.assertEqual(len(result['problems']), 2)

    def test_missing_or_revoked_token(self):
        with mock.patch.dict(os.environ, {TOKEN_ENV: ''}):
            self.assertIn('GOLF_MCP_TOKEN isn\'t set', call('whoami')['error'])
        revoke_token(self.ray)
        self.assertIn('turned off or replaced', call('whoami')['error'])

    def test_someone_elses_game_is_hidden(self):
        mike = make_user('mike')
        game = make_game(mike, [mike])
        self.assertIn('no game', call('get_game', game_id=game.pk)['error'])


class RunMcpCommandTests(TestCase):
    def run_command(self, token):
        out, err = StringIO(), StringIO()
        command = 'golfmcp.management.commands.run_mcp'
        with mock.patch.dict(os.environ, {TOKEN_ENV: token}), \
                mock.patch(f'{command}.configure_logging') as configure_logging, \
                mock.patch(f'{command}.mcp.run') as run:
            call_command('run_mcp', stdout=out, stderr=err)
        configure_logging.assert_called_once()
        run.assert_called_once_with(transport='stdio')
        self.assertEqual(out.getvalue(), '')      # stdout belongs to the MCP protocol
        return err.getvalue()

    def test_says_who_it_acts_as_on_stderr(self):
        ray = make_user('ray')
        self.assertIn('acting as ray', self.run_command(issue_token(ray)))

    def test_starts_without_a_token_but_warns(self):
        self.assertIn('missing or no longer valid', self.run_command(''))

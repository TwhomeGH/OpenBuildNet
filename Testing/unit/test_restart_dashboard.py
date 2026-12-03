"""驗證 dashboard 重啟腳本的 process 辨識與參數沿用。"""
from unittest.mock import patch
import unittest

import restart_dashboard as restart


class RestartDashboardTests(unittest.TestCase):
    def test_is_dashboard_matches_project_script(self):
        """只接受命令列指向 scripts/dashboard.py 的 process。"""
        self.assertTrue(restart.is_dashboard(
            ['python', '-B', 'scripts/dashboard.py', '--peer', 'build-arch']))
        self.assertTrue(restart.is_dashboard(
            ['python', r'F:\OpenBuildNet\scripts\dashboard.py']))
        self.assertFalse(restart.is_dashboard(['python', 'scripts/build.py']))

    def test_parse_options_keeps_host_peers_and_token(self):
        """沿用既有 process 的 host、重複 peer 與 token。"""
        options = restart.parse_options([
            '-B', 'scripts/dashboard.py', '--host', '0.0.0.0',
            '--peer', 'a', '--peer', 'b', '--token', 'secret',
        ])
        self.assertEqual(options.host, '0.0.0.0')
        self.assertEqual(options.peer, ['a', 'b'])
        self.assertEqual(options.token, 'secret')

    def test_start_arguments_keep_token_out_of_command_line(self):
        """新 process 的 token 由環境變數傳遞，不放進命令列。"""
        arguments = restart.start_arguments(18620, '127.0.0.1', ['build-arch'])
        joined = ' '.join(arguments).replace('\\', '/')
        self.assertTrue(joined.endswith('scripts/dashboard.py --port 18620 --host 127.0.0.1 --peer build-arch'))
        self.assertNotIn('secret', arguments)

    def test_restart_inherits_options_and_returns_config(self):
        """停止舊 process 後回傳原本的 host、peers 與 token。"""
        with (
            patch.object(restart, 'listener_pids', side_effect=[{123}, set()]),
            patch.object(restart.psutil, 'Process') as process,
            patch.object(restart, 'stop') as stop,
        ):
            process.return_value.cmdline.return_value = [
                'python', '-B', 'scripts/dashboard.py',
                '--host', '0.0.0.0', '--peer', 'a', '--token', 'secret',
            ]
            config = restart.restart(18620)
        self.assertEqual(config, {'host': '0.0.0.0', 'peers': ['a'], 'token': 'secret'})
        stop.assert_called_once_with(123)

    def test_refuses_foreign_listener(self):
        """連接埠被其他程式占用時拒絕，不殺錯 process。"""
        with (
            patch.object(restart, 'listener_pids', return_value={123}),
            patch.object(restart.psutil, 'Process') as process,
        ):
            process.return_value.cmdline.return_value = ['python', '-m', 'http.server']
            with self.assertRaises(SystemExit):
                restart.restart(18620)


if __name__ == '__main__':
    unittest.main()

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

    def test_parse_options_ignores_old_peer_and_keeps_config(self):
        """沿用 host、config、no-peers 與 token，不沿用舊 --peer。"""
        options = restart.parse_options([
            '-B', 'scripts/dashboard.py', '--host', '0.0.0.0',
            '--peer', 'a', '--config', 'custom.toml', '--no-peers', '--token', 'secret',
        ])
        self.assertEqual(options.host, '0.0.0.0')
        self.assertEqual(options.config, 'custom.toml')
        self.assertTrue(options.no_peers)
        self.assertEqual(options.token, 'secret')
        self.assertFalse(hasattr(options, 'peer'))

    def test_start_arguments_keep_token_out_of_command_line(self):
        """預設不傳 --peer；token 由環境變數傳遞，不放進命令列。"""
        arguments = restart.start_arguments(18620, '127.0.0.1', [])
        joined = ' '.join(arguments).replace('\\', '/')
        self.assertTrue(joined.endswith('scripts/dashboard.py --port 18620 --host 127.0.0.1'))
        self.assertNotIn('--peer', arguments)
        self.assertNotIn('secret', arguments)
        arguments = restart.start_arguments(18620, '127.0.0.1', [], config='config/dashboard.toml')
        self.assertIn('config/dashboard.toml', arguments)

    def test_restart_inherits_options_and_returns_config(self):
        """停止舊 process 後回傳 host、token 與空 peers，讓新 process 讀設定檔。"""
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
        self.assertEqual(config, {'host': '0.0.0.0', 'peers': [], 'no_peers': False,
                                  'token': 'secret', 'config': None})
        stop.assert_called_once_with(123)

    def test_restart_preserves_config_and_local_only(self):
        """舊 process 使用自訂設定或 --no-peers 時沿用，不因重啟改變模式。"""
        with (
            patch.object(restart, 'listener_pids', side_effect=[{123}, set()]),
            patch.object(restart.psutil, 'Process') as process,
            patch.object(restart, 'stop'),
        ):
            process.return_value.cmdline.return_value = [
                'python', '-B', 'scripts/dashboard.py', '--no-peers', '--config', 'custom.toml',
            ]
            config = restart.restart(18620)
        self.assertTrue(config['no_peers'])
        self.assertEqual(config['config'], 'custom.toml')
        self.assertEqual(config['peers'], [])
        arguments = restart.start_arguments(18620, config['host'], config['peers'],
                                            config['no_peers'], config['config'])
        self.assertIn('--no-peers', arguments)
        self.assertIn('custom.toml', arguments)

    def test_restart_explicit_peer_is_forwarded(self):
        """明確指定 --peer 時才覆寫設定檔。"""
        with (
            patch.object(restart, 'listener_pids', side_effect=[{123}, set()]),
            patch.object(restart.psutil, 'Process') as process,
            patch.object(restart, 'stop'),
        ):
            process.return_value.cmdline.return_value = ['python', '-B', 'scripts/dashboard.py']
            config = restart.restart(18620, peers=['temporary'])
        self.assertEqual(config['peers'], ['temporary'])
        arguments = restart.start_arguments(18620, config['host'], config['peers'])
        self.assertIn('--peer', arguments)
        self.assertIn('temporary', arguments)

    def test_restart_without_process_uses_config_host(self):
        """沒有執行中的 dashboard 時，重啟仍依設定檔維持 LAN。"""
        with (
            patch.object(restart, 'listener_pids', return_value=set()),
            patch.object(restart, 'load_host', return_value='0.0.0.0'),
        ):
            config = restart.restart(18620)
        self.assertEqual(config['host'], '0.0.0.0')

    def test_explicit_host_wins_over_config(self):
        """明確 --host 可暫時覆寫設定檔的 LAN 偏好。"""
        with (
            patch.object(restart, 'listener_pids', return_value=set()),
            patch.object(restart, 'load_host', return_value='0.0.0.0'),
        ):
            config = restart.restart(18620, host='127.0.0.1')
        self.assertEqual(config['host'], '127.0.0.1')

    def test_invalid_config_host_is_rejected(self):
        """設定檔 host 型別錯誤時不在猜測下啟動。"""
        with (
            patch.object(restart, 'listener_pids', return_value=set()),
            patch.object(restart, 'load_host', side_effect=ValueError('bad host')),
        ):
            with self.assertRaises(SystemExit):
                restart.restart(18620)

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

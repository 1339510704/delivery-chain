"""SAP 连接器（sapcli 通道，只读）。

sapcli 走 SAP ADT 的官方 CLI，封装了 CSRF/会话/认证，比裸 urllib Basic 稳
（本测试机 sap-test.example.internal 的 ADT 不接受 Basic，直接发会 401；sapcli 能通）。
不需要 PyRFC / NetWeaver RFC SDK。

连接参数来自 config/sap.json 或环境变量 SAP_ASHOST/SAP_CLIENT/...；
凭证绝不写进代码。只做只读查询，不写业务表、不激活对象、不跑写 BAPI。
"""
import os, json, subprocess, shutil
from pathlib import Path
from .base import BaseConnector, ConnectorResult, ConnectorError

CONFIG_PATH = Path(__file__).resolve().parents[1] / 'config' / 'sap.json'


def load_config(path=None):
    """环境变量优先；文件兜底。文件不存在返回空字典。"""
    cfg = {}
    p = Path(path) if path else CONFIG_PATH
    if p.exists():
        try:
            cfg = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            cfg = {}
    env_map = {
        'ashost': 'SAP_ASHOST', 'sysnr': 'SAP_SYSNR', 'client': 'SAP_CLIENT',
        'port': 'SAP_PORT', 'user': 'SAP_USER', 'password': 'SAP_PASSWORD',
        'ssl': 'SAP_SSL',
    }
    for key, env in env_map.items():
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    return cfg


def find_sapcli():
    """跨常见布局定位 sapcli.exe。"""
    cands = []
    appdata = os.environ.get('APPDATA', '')
    if appdata:
        for py in ('Python313', 'Python312', 'Python311'):
            cands.append(os.path.join(appdata, 'Python', py, 'Scripts', 'sapcli.exe'))
    p = shutil.which('sapcli')
    if p:
        cands.append(p)
    for c in cands:
        if c and os.path.exists(c):
            return c
    # pip 装但 bin 不在 PATH：命令名兜底（PATH 里有就能跑）
    return 'sapcli'


class SapAdtConnector(BaseConnector):
    """通过 sapcli 只读访问 SAP。默认超时 30 秒，内网不通时不会挂死。"""

    def __init__(self, name='SAP', config=None, timeout=30):
        super().__init__(name, config or load_config())
        self.timeout = int(self.config.get('timeout', timeout))

    def _cli(self):
        return find_sapcli()

    def _conn_args(self):
        c = self.config
        host = c.get('ashost') or c.get('host')
        if not host:
            raise ConnectorError('未配置 SAP ashost（config/sap.json 或 SAP_ASHOST）')
        if not c.get('user') or not c.get('password'):
            raise ConnectorError('未配置 SAP user/password（config/sap.json 或环境变量）')
        args = ['--ashost', host, '--sysnr', str(c.get('sysnr', '00')),
                '--client', str(c.get('client', '300')),
                '--port', str(c.get('port') or (8000 + int(c.get('sysnr', '00') or 0)))]
        if str(c.get('ssl', 'no')).lower() in ('no', 'false', '0'):
            args.append('--no-ssl')
        # 用户名必须大写，小写在某些 ADT 接口会 401
        args += ['--user', str(c['user']).upper(), '--password', str(c['password'])]
        return args

    def _run(self, cli_args):
        cmd = [self._cli()] + self._conn_args() + cli_args
        env = os.environ.copy()
        env['PYTHONUTF8'] = '1'
        env['PYTHONIOENCODING'] = 'utf-8'
        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               encoding='utf-8', errors='replace',
                               timeout=self.timeout, env=env)
        except subprocess.TimeoutExpired:
            raise ConnectorError(f'sapcli 执行超时（>{self.timeout}s），检查网络/VPN/主机')
        except FileNotFoundError:
            raise ConnectorError('找不到 sapcli；先 pip install sapcli 或配置 SAPCLI_PATH')
        out = (r.stdout or '') + (r.stderr or '')
        return r.returncode, out

    def test(self):
        """连通性+认证测试：读 T000 表结构。失败降级，不伪装成功。"""
        try:
            code, out = self._run(['table', 'read', 't000'])
            if code == 0 and 'define table t000' in out:
                return ConnectorResult(True, {'checked': 't000', 'client': self.config.get('client')},
                                       self.name, 'real', freshness='live').to_dict()
            if 'Unauthorized' in out or '401' in out:
                return ConnectorResult(False, None, self.name, 'degraded',
                                       warnings=['SAP 认证失败（401）；用户名必须大写，检查密码/账号']).to_dict()
            return ConnectorResult(False, None, self.name, 'degraded',
                                   warnings=[out.strip()[:300] or f'sapcli exit={code}']).to_dict()
        except ConnectorError as e:
            return ConnectorResult(False, None, self.name, 'degraded', warnings=[str(e)]).to_dict()

    def query_table(self, table, where='', max_rows=50):
        """通过 sapcli datapreview osql 只读查表。"""
        allowed = self.config.get('allowed_tables', [])
        if allowed and table.lower() not in [t.lower() for t in allowed]:
            raise ConnectorError(f'表 {table} 不在只读白名单')
        sql = f'SELECT * FROM {table}' + (f' WHERE {where}' if where else '')
        try:
            code, out = self._run(['datapreview', 'osql', sql, '--rows', str(max_rows)])
            return ConnectorResult(code == 0, out.strip(), self.name,
                                   'real' if code == 0 else 'degraded', freshness='live',
                                   warnings=[] if code == 0 else [out.strip()[:300]]).to_dict()
        except ConnectorError as e:
            return ConnectorResult(False, None, self.name, 'degraded', warnings=[str(e)]).to_dict()

    def call(self, capability, payload=None):
        """能力名 -> 白名单表路由，防注入，禁止写业务表。"""
        allowed = self.config.get('allowed_tables', ['mara', 'makt', 'mard', 't000', 'vbak', 'vbap', 'mcard'])
        routes = self.config.get('routes', {})
        table = routes.get(capability)
        if not table or table.lower() not in [t.lower() for t in allowed]:
            raise ConnectorError(f'能力 {capability} 未配置只读表路由或表不在白名单')
        where = (payload or {}).get('where', '')
        return self.query_table(table, where, (payload or {}).get('max_rows', 50))

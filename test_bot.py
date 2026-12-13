import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
import bot

class TrialTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.d=bot.open_db(self.tmp.name+"/test.sqlite3")
        with self.d:
            self.d.execute("INSERT INTO users(id) VALUES(100)")
            self.d.execute("INSERT INTO servers VALUES(1,'http://10.0.0.1:8000','http://10.0.0.1:8000','sub.example.org','admin','secret')")
            self.d.execute("INSERT INTO plans(server,title,bytes,days,cap,groups) VALUES(1,'Test',100000000,1,1,'[2]')")
    def tearDown(self):
        self.d.close()
        self.tmp.cleanup()
    def test_exact_volume(self):
        self.assertEqual(bot.volume("0.1"),100_000_000)
        self.assertEqual(bot.volume("0.2"),200_000_000)
        for v in ("0","NaN","-1","inf"):
            with self.assertRaises(bot.Invalid): bot.volume(v)
    def test_address(self):
        self.assertEqual(bot.ip_base("10.121.21.34:8000"),"http://10.121.21.34:8000")
        for v in ("10.0.0.1:8000/dashboard","999.0.0.1:8000","10.0.0.1:0"):
            with self.assertRaises(bot.Invalid): bot.ip_base(v)
        self.assertEqual(bot.sub_link("http://10.0.0.1:8000/sub/abc?q=x","sub.example.org"),"https://sub.example.org/sub/abc?q=x")
    def test_reserve_retry_limit_reset(self):
        a=bot.reserve(self.d,100,1)
        b=bot.reserve(self.d,100,1)
        self.assertEqual(a["remark"],b["remark"])
        with self.d: self.d.execute("UPDATE claims SET status='done',link='https://sub.example.org/sub/abc' WHERE id=?",(a["id"],))
        self.assertEqual(bot.reserve(self.d,100,1)["id"],a["id"])
        with self.d: self.d.execute("UPDATE users SET epoch=epoch+1 WHERE id=100")
        c=bot.reserve(self.d,100,1)
        self.assertNotEqual(c["id"],a["id"])
        self.assertEqual(json.loads(c["payload"])["data_limit"],100000000)
    def test_blocked(self):
        with self.d: self.d.execute("UPDATE users SET blocked=1 WHERE id=100")
        with self.assertRaises(bot.Invalid): bot.reserve(self.d,100,1)
    def test_api_creation(self):
        p=bot.Panel(self.d.execute("SELECT * FROM servers").fetchone())
        c=bot.reserve(self.d,100,1)
        body=json.loads(c["payload"])
        r={"username":body["username"],"data_limit":body["data_limit"],"expire":datetime.fromtimestamp(body["expire"],timezone.utc).isoformat(),"subscription_url":"/sub/test"}
        with patch.object(p,"lookup",return_value=None),patch.object(p,"call",return_value=r) as call:
            self.assertEqual(p.provision(body),"https://sub.example.org/sub/test")
            call.assert_called_once_with("/api/user","POST",body)
        with patch.object(p,"lookup",return_value=r),patch.object(p,"call") as call:
            self.assertEqual(p.provision(body),"https://sub.example.org/sub/test")
            call.assert_not_called()
    def test_non_admin_no_management(self):
        b=bot.Bot({"admin_id":99,"token":"123:abc"},self.d)
        with patch.object(b,"send") as send:
            b.callback(100,"a:confirmreset")
            send.assert_not_called()
        self.assertEqual(self.d.execute("SELECT epoch FROM users WHERE id=100").fetchone()[0],0)

if __name__=="__main__": unittest.main()

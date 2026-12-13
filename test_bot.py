import json
import tempfile
import os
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
        r={"username":body["username"],"data_limit":body["data_limit"],"expire":datetime.fromtimestamp(body["expire"],timezone.utc).isoformat(),"subscription_url":"/sub/test","note":body["note"]}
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

    def test_numeric_remark_and_collision(self):
        c=bot.reserve(self.d,100,1)
        self.assertRegex(c["remark"],r"^[1-9][0-9]{4}$")
        payload=json.loads(c["payload"])
        p=bot.Panel(self.d.execute("SELECT * FROM servers").fetchone())
        with patch.object(p,"lookup",return_value={"username":c["remark"],"note":"another user's account"}):
            with self.assertRaises(bot.RemarkConflict): p.provision(payload)
    def test_admin_wizards_and_reports(self):
        b=bot.Bot({"admin_id":99,"token":"123:abc"},self.d)
        with self.d: self.d.execute("INSERT INTO admins VALUES(101)")
        with patch.object(b,"send"):
            b.callback(99,"a:welcome")
            b.callback(101,"a:addadmin")
            b.message(99,{"text":"سلام جدید"})
            self.assertEqual(b.get("welcome"),"سلام جدید")
            b.message(101,{"text":"102"})
            self.assertTrue(b.is_admin(102))
            b.register({"id":103,"username":"example"})
            self.assertEqual({r[0] for r in self.d.execute("SELECT uid FROM outbox")},{99,101,102})
            b.callback(101,"a:confirmadmin:102")
            self.assertFalse(b.is_admin(102))
            with self.assertRaises(bot.Invalid): b.callback(101,"a:confirmadmin:99")
    def test_encrypted_restore(self):
        b=bot.Bot({"admin_id":99,"token":"123:abc"},self.d)
        b.put("welcome","old")
        b.put("offset","1")
        with self.d: self.d.execute("INSERT INTO admins VALUES(101)")
        backup=b.backup_bytes()
        self.assertNotIn(b"secret",backup)
        b.put("welcome","new")
        b.put("offset","5")
        with self.d: self.d.execute("DELETE FROM admins")
        with patch.dict(os.environ,{"RAMAN_DATA":self.tmp.name}):
            b.restore_bytes(backup)
        self.assertEqual(b.get("welcome"),"old")
        self.assertEqual(b.get("offset"),"5")
        self.assertTrue(b.is_admin(101))
        wrong=bot.Bot({"admin_id":99,"token":"123:other"},self.d)
        with self.assertRaises(bot.Invalid): wrong.restore_bytes(backup)
        with self.assertRaises(bot.Invalid): b.restore_bytes(backup[:-2]+b"xx")
    def test_auto_backup_schedule(self):
        b=bot.Bot({"admin_id":99,"token":"123:abc"},self.d)
        b.put("backup_minutes","120")
        b.put("backup_last","100")
        with patch("bot.time.time",return_value=7299),patch.object(b,"send_document") as send:
            b.auto_backup()
            send.assert_not_called()
        with patch("bot.time.time",return_value=7300),patch.object(b,"send_document") as send:
            b.auto_backup()
            send.assert_called_once()
            self.assertEqual(b.get("backup_last"),"7300")

    def test_panel_error_is_specific(self):
        import requests
        with patch.object(bot.requests.Session,"request",side_effect=requests.exceptions.ConnectTimeout()):
            with self.assertRaises(bot.Fault) as ctx:
                bot.http("http://10.0.0.1:8000/api/admin/token","POST",{"password":"secret"},True)
            self.assertIn("10.0.0.1:8000",str(ctx.exception))
            self.assertNotIn("secret",str(ctx.exception))
    def test_async_panel_completion(self):
        from concurrent.futures import Future
        b=bot.Bot({"admin_id":99,"token":"123:abc"},self.d)
        w={"step":"password"}
        b.wizards[99]=w
        f=Future()
        s={"base":"http://10.0.0.2:8000","domain":"example.org","login":"admin","password":"secret"}
        b.pending_logins[99]=(w,s,f)
        with patch.object(b,"send"):
            b.finish_logins()
            self.assertIn(99,b.pending_logins)
            f.set_result(s["base"])
            b.finish_logins()
            self.assertNotIn(99,b.pending_logins)
            self.assertIsNotNone(b.row("SELECT * FROM servers WHERE base=?",(s["base"],)))

if __name__=="__main__": unittest.main()

"""What picture a post's card gets (first frame for videos and GIFs)."""
import types
import unittest

import bot


def att(ctype, url, proxy="https://media.discordapp.net/x?ex=1"):
    return types.SimpleNamespace(content_type=ctype, url=url, proxy_url=proxy)


def emb(etype, url=None, image=None, thumb=None):
    part = lambda u: types.SimpleNamespace(url=u)
    return types.SimpleNamespace(type=etype, url=url, image=part(image), thumbnail=part(thumb))


def msg(attachments=(), embeds=(), content=""):
    return types.SimpleNamespace(attachments=list(attachments), embeds=list(embeds), content=content)


class MediaTests(unittest.TestCase):
    def test_image_is_the_big_picture(self):
        self.assertEqual(bot.find_media(msg([att("image/png", "https://cdn/a.png")])),
                         ("https://cdn/a.png", "image", ""))

    def test_uploaded_gif_uses_first_frame(self):
        pic, kind, _ = bot.find_media(msg([att("image/gif", "https://cdn/a.gif",
                                               "https://media/a.gif?ex=1")]))
        self.assertEqual((pic, kind), ("https://media/a.gif?ex=1&format=png", "gif"))

    def test_uploaded_video_uses_first_frame(self):
        pic, kind, play = bot.find_media(msg([att("video/mp4", "https://cdn/v.mp4",
                                                  "https://media/v.mp4?ex=1")]))
        self.assertEqual((pic, kind, play), ("https://media/v.mp4?ex=1&format=jpeg", "video", ""))

    def test_proxy_without_query(self):
        pic, _, _ = bot.find_media(msg([att("video/mp4", "u", "https://media/v.mp4")]))
        self.assertEqual(pic, "https://media/v.mp4?format=jpeg")

    def test_tenor_gif_uses_its_still(self):
        m = msg(embeds=[emb("gifv", url="https://tenor.com/view/x-1", thumb="https://t/x.png")])
        self.assertEqual(bot.find_media(m), ("https://t/x.png", "gif", ""))

    def test_youtube_uses_its_thumbnail(self):
        m = msg(embeds=[emb("video", url="https://www.youtube.com/watch?v=abc", thumb="https://i/y.jpg")])
        self.assertEqual(bot.find_media(m), ("https://i/y.jpg", "video", ""))

    def test_article_link_shows_its_preview_picture(self):
        m = msg(embeds=[emb("article", url="https://news/x", thumb="https://news/x.jpg")])
        self.assertEqual(bot.find_media(m), ("https://news/x.jpg", "link", ""))

    def test_link_without_preview_has_no_picture(self):
        self.assertEqual(bot.find_media(msg(content="https://medal.tv/clip/1")), (None, "", ""))

    def test_text_only(self):
        self.assertEqual(bot.find_media(msg(content="hello")), (None, "", ""))


if __name__ == "__main__":
    unittest.main()

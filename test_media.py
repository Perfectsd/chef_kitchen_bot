"""What picture / playable link a post's card gets."""
import types
import unittest

import bot


def att(ctype, url, proxy="https://media/x"):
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

    def test_uploaded_gif_is_a_picture_that_moves(self):
        self.assertEqual(bot.find_media(msg([att("image/gif", "https://cdn/a.gif")]))[0],
                         "https://cdn/a.gif")

    def test_uploaded_video_plays_under_the_card(self):
        self.assertEqual(bot.find_media(msg([att("video/mp4", "https://cdn/v.mp4?ex=1")])),
                         (None, "video", "https://cdn/v.mp4?ex=1"))

    def test_tenor_gif_embed_plays(self):
        m = msg(embeds=[emb("gifv", url="https://tenor.com/view/x-1", thumb="https://t/x.png")])
        self.assertEqual(bot.find_media(m), (None, "video", "https://tenor.com/view/x-1"))

    def test_youtube_plays(self):
        m = msg(embeds=[emb("video", url="https://www.youtube.com/watch?v=abc", thumb="https://i/y.jpg")])
        self.assertEqual(bot.find_media(m)[2], "https://www.youtube.com/watch?v=abc")

    def test_tenor_link_without_preview_still_plays(self):
        m = msg(content="lol https://tenor.com/view/bro-billy-chill-123")
        self.assertEqual(bot.find_media(m), (None, "video", "https://tenor.com/view/bro-billy-chill-123"))

    def test_article_link_shows_its_preview_picture(self):
        m = msg(embeds=[emb("article", url="https://news/x", thumb="https://news/x.jpg")])
        self.assertEqual(bot.find_media(m), ("https://news/x.jpg", "link", ""))

    def test_random_link_is_not_played(self):
        self.assertEqual(bot.find_media(msg(content="see https://example.com/page")), (None, "", ""))

    def test_text_only(self):
        self.assertEqual(bot.find_media(msg(content="hello")), (None, "", ""))


if __name__ == "__main__":
    unittest.main()

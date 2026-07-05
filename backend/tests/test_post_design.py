import unittest

from ai_dubbing_worker.post_design import (
    DesignRect,
    PostDesign,
    PostText,
    build_extra_blur_filters,
    build_text_filters,
)


class PostDesignTest(unittest.TestCase):
    def test_build_extra_blur_filters_scales_canvas_rects(self) -> None:
        design = PostDesign(
            blur_rects=[DesignRect(x=64, y=36, width=128, height=72)],
            texts=[],
        )

        filters, last_stream = build_extra_blur_filters(
            design=design,
            input_stream="v_mask",
            canvas_size=(640, 360),
            video_size=(1280, 720),
        )

        self.assertEqual(last_stream, "v_blur_extra_0")
        joined = ";".join(filters)
        self.assertIn("crop=w=256:h=144:x=128:y=72", joined)
        self.assertIn("boxblur=", joined)
        self.assertIn("[base_extra_0][blur_extra_0]overlay=x=128:y=72[v_blur_extra_0]", joined)

    def test_build_text_filters_escapes_user_text_and_scales_position(self) -> None:
        design = PostDesign(
            blur_rects=[],
            texts=[
                PostText(
                    text="Lương: 100% 'OK'",
                    rect=DesignRect(x=320, y=180, width=160, height=60),
                    font_size=18,
                )
            ],
        )

        filters, last_stream = build_text_filters(
            design=design,
            input_stream="v_sub",
            canvas_size=(640, 360),
            video_size=(1280, 720),
        )

        self.assertEqual(last_stream, "v_text_0")
        self.assertEqual(len(filters), 1)
        self.assertIn("drawtext=", filters[0])
        self.assertIn("text='Lương\\: 100\\% \\'OK\\''", filters[0])
        self.assertIn("x=640", filters[0])
        self.assertIn("y=360", filters[0])
        self.assertIn("fontsize=36", filters[0])


if __name__ == "__main__":
    unittest.main()

package org.manproject.lookback;

// декодер кадрів для LookBack: медіаекстрактор + апаратний медіакодек
// кадр з декодера переводжу з юв в бгр одразу в потрібному розмірі
// роустрайд, піксельстрайд і кроп беру з самого імеджа для кожного кадру
// з пайтона викликається через пайджніус (video_fast.py)

import android.graphics.Bitmap;
import android.graphics.Matrix;
import android.graphics.Rect;
import android.media.Image;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.os.Build;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.TreeSet;

public class FrameGrabber {
    // скільки чекаю вихідний кадр за один раз (мкс)
    private static final long OUTPUT_TIMEOUT_US = 5000;
    // стільки разів підряд нема кадру - декодер завис
    private static final int MAX_EMPTY_TRIES = 2000;

    private MediaExtractor extractor;
    private MediaCodec codec;
    private final MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
    private boolean inputDone = false;
    private boolean outputDone = false;
    // номер вихідного буфера з поточним кадром, -1 якщо нема
    private int heldIndex = -1;

    private int colorStandard = 0;
    private int colorRange = 0;

    public String mime = "";
    public int width = 0;
    public int height = 0;
    public long durationUs = 0;
    public float frameRate = 0;
    // час поточного кадру (мкс)
    public long framePtsUs = -1;
    // розмір останнього кадру зі смолБгр
    public int outWidth = 0;
    public int outHeight = 0;

    public FrameGrabber(String path) throws IOException {
        extractor = new MediaExtractor();
        try {
            extractor.setDataSource(path);
            int track = -1;
            MediaFormat format = null;
            for (int i = 0; i < extractor.getTrackCount(); i++) {
                MediaFormat trackFormat = extractor.getTrackFormat(i);
                String trackMime = trackFormat.getString(MediaFormat.KEY_MIME);
                if (trackMime != null && trackMime.startsWith("video/")) {
                    track = i;
                    format = trackFormat;
                    mime = trackMime;
                    break;
                }
            }
            if (track < 0) {
                throw new IOException("у файлі нема відео");
            }
            extractor.selectTrack(track);

            width = format.getInteger(MediaFormat.KEY_WIDTH);
            height = format.getInteger(MediaFormat.KEY_HEIGHT);
            if (format.containsKey(MediaFormat.KEY_DURATION)) {
                durationUs = format.getLong(MediaFormat.KEY_DURATION);
            }
            frameRate = readFrameRate(format);
            readColorInfo(format);

            format.setInteger(MediaFormat.KEY_COLOR_FORMAT,
                    MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
            codec = MediaCodec.createDecoderByType(mime);
            codec.configure(format, null, null, 0);
            codec.start();
        } catch (IOException | RuntimeException error) {
            release();
            throw error;
        }
    }

    private static float readFrameRate(MediaFormat format) {
        if (!format.containsKey(MediaFormat.KEY_FRAME_RATE)) {
            return 0;
        }
        try {
            return format.getInteger(MediaFormat.KEY_FRAME_RATE);
        } catch (RuntimeException error) {
            try {
                return format.getFloat(MediaFormat.KEY_FRAME_RATE);
            } catch (RuntimeException error2) {
                return 0;
            }
        }
    }

    private void readColorInfo(MediaFormat format) {
        if (Build.VERSION.SDK_INT < 24) {
            return;
        }
        try {
            if (format.containsKey(MediaFormat.KEY_COLOR_STANDARD)) {
                colorStandard = format.getInteger(MediaFormat.KEY_COLOR_STANDARD);
            }
            if (format.containsKey(MediaFormat.KEY_COLOR_RANGE)) {
                colorRange = format.getInteger(MediaFormat.KEY_COLOR_RANGE);
            }
        } catch (RuntimeException error) {
            // лишаю що було
        }
    }

    public void release() {
        if (codec != null) {
            try {
                releaseHeld();
            } catch (RuntimeException error) {
                // далі все одно закриваю
            }
            try {
                codec.stop();
            } catch (RuntimeException error) {
                // вже зупинений
            }
            try {
                codec.release();
            } catch (RuntimeException error) {
                // вже закритий
            }
            codec = null;
        }
        if (extractor != null) {
            try {
                extractor.release();
            } catch (RuntimeException error) {
                // вже закритий
            }
            extractor = null;
        }
    }

    private void releaseHeld() {
        if (heldIndex >= 0) {
            codec.releaseOutputBuffer(heldIndex, false);
            heldIndex = -1;
        }
    }

    // ---------- ключові кадри ----------

    // медіана відстані між ключовими кадрами в секундах, -1 якщо не вийшло
    // декодер не чіпаю, дивлюсь тільки прапорці семплів
    // після цього треба викликати сікТу або рівайнд
    public double estimateGopSec(double windowSec) {
        if (durationUs <= 0) {
            return -1;
        }
        TreeSet<Long> times = new TreeSet<>();
        double[] points = {0.2, 0.5, 0.8};
        for (double point : points) {
            long start = (long) (durationUs * point);
            long end = start + (long) (windowSec * 1000000L);
            extractor.seekTo(start, MediaExtractor.SEEK_TO_PREVIOUS_SYNC);
            int steps = 0;
            while (steps < 20000) {
                steps++;
                long sampleTime = extractor.getSampleTime();
                if (sampleTime < 0 || sampleTime > end) {
                    break;
                }
                if ((extractor.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_SYNC) != 0) {
                    times.add(sampleTime);
                }
                if (!extractor.advance()) {
                    break;
                }
            }
        }

        ArrayList<Long> gaps = new ArrayList<>();
        Long previous = null;
        for (Long time : times) {
            if (previous != null && time - previous > 50000) {
                gaps.add(time - previous);
            }
            previous = time;
        }
        if (gaps.isEmpty()) {
            return -1;
        }
        Collections.sort(gaps);
        int middle = gaps.size() / 2;
        double median;
        if (gaps.size() % 2 == 1) {
            median = gaps.get(middle);
        } else {
            median = (gaps.get(middle - 1) + gaps.get(middle)) / 2.0;
        }
        return median / 1000000.0;
    }

    // ---------- декодування ----------

    public void rewind() {
        seekTo(0);
    }

    // перехід на ключовий кадр перед потрібним часом
    public void seekTo(long targetUs) {
        releaseHeld();
        extractor.seekTo(Math.max(0, targetUs), MediaExtractor.SEEK_TO_PREVIOUS_SYNC);
        codec.flush();
        inputDone = false;
        outputDone = false;
    }

    private void feedInput() {
        for (int k = 0; k < 4 && !inputDone; k++) {
            int inIndex = codec.dequeueInputBuffer(0);
            if (inIndex < 0) {
                return;
            }
            ByteBuffer buffer = codec.getInputBuffer(inIndex);
            int size = extractor.readSampleData(buffer, 0);
            if (size < 0) {
                codec.queueInputBuffer(inIndex, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                inputDone = true;
            } else {
                codec.queueInputBuffer(inIndex, 0, size, extractor.getSampleTime(), 0);
                extractor.advance();
            }
        }
    }

    // наступний кадр по порядку, false якщо відео скінчилось
    public boolean nextFrame() {
        releaseHeld();
        int empty = 0;
        while (!outputDone) {
            if (!inputDone) {
                feedInput();
            }
            int index = codec.dequeueOutputBuffer(info, OUTPUT_TIMEOUT_US);
            if (index >= 0) {
                empty = 0;
                if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                    outputDone = true;
                }
                if (info.size > 0) {
                    heldIndex = index;
                    framePtsUs = info.presentationTimeUs;
                    return true;
                }
                codec.releaseOutputBuffer(index, false);
            } else if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                readColorInfo(codec.getOutputFormat());
            } else if (index == MediaCodec.INFO_TRY_AGAIN_LATER) {
                empty++;
                if (empty > MAX_EMPTY_TRIES) {
                    throw new IllegalStateException("декодер не дає кадрів");
                }
            }
        }
        return false;
    }

    // кадр біля потрібного часу: стрибаю на ключовий кадр перед ним і декодую вперед
    // беру перший кадр, у якого час + пів кадру >= потрібний час,
    // або кадр після максФорвард кроків, або останній кадр відео
    public boolean grabNear(long targetUs, int maxForward, long halfFrameUs) {
        seekTo(targetUs);
        int decoded = 0;
        long lastPts = -1;
        while (nextFrame()) {
            decoded++;
            lastPts = framePtsUs;
            if (framePtsUs + halfFrameUs >= targetUs) {
                return true;
            }
            if (decoded > maxForward) {
                return true;
            }
            if (outputDone) {
                return true;
            }
        }
        // відео скінчилось раніше за потрібний час - ще раз декодую до останнього кадру
        if (lastPts >= 0) {
            seekTo(lastPts);
            while (nextFrame()) {
                if (framePtsUs >= lastPts) {
                    return true;
                }
            }
        }
        return false;
    }

    // ---------- юв в ргб ----------

    // коефіцієнти * 1024: [масштаб і зсув яскравості, rv, gu, gv, bu]
    private int[] colorCoeffs(int frameWidth, int frameHeight) {
        boolean full = colorRange == MediaFormat.COLOR_RANGE_FULL;
        int standard = colorStandard;
        if (standard == 0) {
            if (Math.min(frameWidth, frameHeight) >= 720) {
                standard = MediaFormat.COLOR_STANDARD_BT709;
            } else {
                standard = MediaFormat.COLOR_STANDARD_BT601_PAL;
            }
        }
        double rv, gu, gv, bu;
        if (standard == MediaFormat.COLOR_STANDARD_BT709) {
            rv = full ? 1.5748 : 1.793;
            gu = full ? 0.1873 : 0.213;
            gv = full ? 0.4681 : 0.533;
            bu = full ? 1.8556 : 2.112;
        } else if (standard == MediaFormat.COLOR_STANDARD_BT2020) {
            rv = full ? 1.4746 : 1.678;
            gu = full ? 0.1646 : 0.187;
            gv = full ? 0.5714 : 0.650;
            bu = full ? 1.8814 : 2.141;
        } else {
            rv = full ? 1.402 : 1.596;
            gu = full ? 0.344 : 0.391;
            gv = full ? 0.714 : 0.813;
            bu = full ? 1.772 : 2.018;
        }
        int yScale = full ? 1024 : 1192;
        int yOffset = full ? 0 : 16;
        return new int[] {yScale, yOffset, (int) (rv * 1024), (int) (gu * 1024),
                (int) (gv * 1024), (int) (bu * 1024)};
    }

    private static int clamp(int value) {
        if (value < 0) {
            return 0;
        }
        if (value > 255) {
            return 255;
        }
        return value;
    }

    // розмір видимої частини поточного кадру [ширина, висота]
    public int[] frameSize() {
        Image image = heldImage();
        try {
            Rect crop = cropOf(image);
            return new int[] {crop.width(), crop.height()};
        } finally {
            image.close();
        }
    }

    private Image heldImage() {
        if (heldIndex < 0) {
            throw new IllegalStateException("нема кадру");
        }
        Image image = codec.getOutputImage(heldIndex);
        if (image == null) {
            throw new IllegalStateException("декодер не дав імедж");
        }
        return image;
    }

    private static Rect cropOf(Image image) {
        Rect crop = image.getCropRect();
        int imageWidth = image.getWidth();
        int imageHeight = image.getHeight();
        if (crop == null || crop.width() <= 0 || crop.height() <= 0) {
            return new Rect(0, 0, imageWidth, imageHeight);
        }
        int left = Math.max(0, crop.left);
        int top = Math.max(0, crop.top);
        int right = Math.min(imageWidth, crop.right);
        int bottom = Math.min(imageHeight, crop.bottom);
        return new Rect(left, top, right, bottom);
    }

    // переводжу поточний кадр у розмір аутВ на аутХ
    // яскравість усереднюю по блоку (до 3x3 точок), колір беру з центру блоку
    // bgr не нал - пишу б, г, р байтами; argb не нал - пишу інти для бітмапа
    private void convert(int outW, int outH, byte[] bgr, int[] argb) {
        Image image = heldImage();
        try {
            Rect crop = cropOf(image);
            int cropLeft = crop.left;
            int cropTop = crop.top;
            int cropWidth = crop.width();
            int cropHeight = crop.height();

            Image.Plane[] planes = image.getPlanes();
            ByteBuffer yBuf = planes[0].getBuffer();
            ByteBuffer uBuf = planes[1].getBuffer();
            ByteBuffer vBuf = planes[2].getBuffer();
            int yRow = planes[0].getRowStride();
            int yPix = planes[0].getPixelStride();
            int uRow = planes[1].getRowStride();
            int uPix = planes[1].getPixelStride();
            int vRow = planes[2].getRowStride();
            int vPix = planes[2].getPixelStride();
            int yLimit = yBuf.limit();
            int uLimit = uBuf.limit();
            int vLimit = vBuf.limit();

            int[] k = colorCoeffs(cropWidth, cropHeight);

            int out = 0;
            for (int oy = 0; oy < outH; oy++) {
                int y0 = (int) ((long) oy * cropHeight / outH);
                int y1 = (int) ((long) (oy + 1) * cropHeight / outH);
                if (y1 <= y0) {
                    y1 = y0 + 1;
                }
                int ny = Math.min(3, y1 - y0);
                for (int ox = 0; ox < outW; ox++) {
                    int x0 = (int) ((long) ox * cropWidth / outW);
                    int x1 = (int) ((long) (ox + 1) * cropWidth / outW);
                    if (x1 <= x0) {
                        x1 = x0 + 1;
                    }
                    int nx = Math.min(3, x1 - x0);

                    int sumY = 0;
                    for (int j = 0; j < ny; j++) {
                        int sy = cropTop + y0 + (2 * j + 1) * (y1 - y0) / (2 * ny);
                        int rowBase = sy * yRow;
                        for (int i = 0; i < nx; i++) {
                            int sx = cropLeft + x0 + (2 * i + 1) * (x1 - x0) / (2 * nx);
                            int index = rowBase + sx * yPix;
                            if (index < yLimit) {
                                sumY += yBuf.get(index) & 0xff;
                            } else {
                                sumY += 16;
                            }
                        }
                    }
                    int lum = sumY / (nx * ny);

                    int chromaX = (cropLeft + (x0 + x1) / 2) / 2;
                    int chromaY = (cropTop + (y0 + y1) / 2) / 2;
                    int uIndex = chromaY * uRow + chromaX * uPix;
                    int vIndex = chromaY * vRow + chromaX * vPix;
                    int u = (uIndex < uLimit ? (uBuf.get(uIndex) & 0xff) : 128) - 128;
                    int v = (vIndex < vLimit ? (vBuf.get(vIndex) & 0xff) : 128) - 128;

                    int c = (lum - k[1]) * k[0];
                    int r = clamp((c + k[2] * v + 512) >> 10);
                    int g = clamp((c - k[3] * u - k[4] * v + 512) >> 10);
                    int b = clamp((c + k[5] * u + 512) >> 10);

                    if (bgr != null) {
                        bgr[out * 3] = (byte) b;
                        bgr[out * 3 + 1] = (byte) g;
                        bgr[out * 3 + 2] = (byte) r;
                    } else {
                        argb[out] = 0xff000000 | (r << 16) | (g << 8) | b;
                    }
                    out++;
                }
            }
        } finally {
            image.close();
        }
    }

    // зменшений кадр для джеміні, без повороту
    // максВідс - ширина після повороту (для 90 і 270 це висота кадру)
    // розмір пишу в аутВідс і аутХайт
    public byte[] smallBgr(int maxWidth, int rotation) {
        int[] size = frameSize();
        int frameWidth = size[0];
        int frameHeight = size[1];
        int limitSide = (rotation == 90 || rotation == 270) ? frameHeight : frameWidth;
        double scale = 1.0;
        if (limitSide > maxWidth) {
            scale = (double) maxWidth / limitSide;
        }
        outWidth = Math.max(2, (int) (frameWidth * scale));
        outHeight = Math.max(2, (int) (frameHeight * scale));
        byte[] bgr = new byte[outWidth * outHeight * 3];
        convert(outWidth, outHeight, bgr, null);
        return bgr;
    }

    // поточний кадр у джпег з поворотом
    // максВідс <= 0 - повний розмір
    public boolean saveJpeg(String path, int rotation, int maxWidth, int quality) {
        int[] size = frameSize();
        int frameWidth = size[0];
        int frameHeight = size[1];
        int limitSide = (rotation == 90 || rotation == 270) ? frameHeight : frameWidth;
        double scale = 1.0;
        if (maxWidth > 0 && limitSide > maxWidth) {
            scale = (double) maxWidth / limitSide;
        }
        int w = Math.max(2, (int) (frameWidth * scale));
        int h = Math.max(2, (int) (frameHeight * scale));
        int[] argb = new int[w * h];
        convert(w, h, null, argb);

        Bitmap bitmap = Bitmap.createBitmap(argb, w, h, Bitmap.Config.ARGB_8888);
        if (rotation == 90 || rotation == 180 || rotation == 270) {
            Matrix matrix = new Matrix();
            matrix.postRotate(rotation);
            Bitmap rotated = Bitmap.createBitmap(bitmap, 0, 0, w, h, matrix, true);
            if (rotated != bitmap) {
                bitmap.recycle();
                bitmap = rotated;
            }
        }

        boolean ok = false;
        FileOutputStream stream = null;
        try {
            stream = new FileOutputStream(path);
            ok = bitmap.compress(Bitmap.CompressFormat.JPEG, quality, stream);
        } catch (IOException error) {
            ok = false;
        } finally {
            if (stream != null) {
                try {
                    stream.close();
                } catch (IOException error) {
                    ok = false;
                }
            }
            bitmap.recycle();
        }
        if (!ok) {
            new File(path).delete();
        }
        return ok;
    }
}

package org.manproject.lookback;

import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.io.File;
import java.io.FileWriter;

import org.kivy.android.PythonService;

// сервіс аналізу, його ім'я стоїть в андроїд.сервіс_клас_нейм у білдозер.спек
// на андроїд 15 дається десь 6 годин на добу, потім система кличе onTimeout
// і сервіс має сам зупинитись за кілька секунд, інакше буде вилет
public class LookBackService extends PythonService {

    private static final String TAG = "LookBackService";
    private static final String FLAG_NAME = "fgs_timeout.flag";
    private static final long STOP_DELAY = 3000;

    // @Override тут нема спеціально, метод є тільки з апі 35, щоб збиралось на будь-якому апі
    public void onTimeout(int startId, int fgsType) {
        handleTimeout();
    }

    public void onTimeout(int startId) {
        handleTimeout();
    }

    private void handleTimeout() {
        Log.w(TAG, "time limit reached");

        // пишу прапор у файл, сервіс.пай його побачить і сам вийде
        try {
            File flag = new File(getFilesDir(), FLAG_NAME);
            FileWriter writer = new FileWriter(flag, false);
            writer.write(String.valueOf(System.currentTimeMillis()));
            writer.close();
        } catch (Exception e) {
            Log.e(TAG, "cannot write flag", e);
        }

        // через 3 секунди зупиняю сервіс примусово, навіть якщо пайтон завис
        new Handler(Looper.getMainLooper()).postDelayed(new Runnable() {
            @Override
            public void run() {
                stopSelf();
            }
        }, STOP_DELAY);
    }
}
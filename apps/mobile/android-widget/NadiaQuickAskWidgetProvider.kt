package ai.nadia.companion.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.RemoteViews

/**
 * Lightweight Android Home Screen widget for 1-tap Ask Mochi, Voice, and Smart Home actions.
 */
class NadiaQuickAskWidgetProvider : AppWidgetProvider() {

    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray
    ) {
        for (appWidgetId in appWidgetIds) {
            val views = RemoteViews(context.packageName, R.layout.nadia_widget_layout)

            views.setOnClickPendingIntent(
                R.id.btn_widget_ask,
                buildDeepLinkIntent(context, "nadia://quick-ask", 101)
            )
            views.setOnClickPendingIntent(
                R.id.btn_widget_voice,
                buildDeepLinkIntent(context, "nadia://voice", 102)
            )
            views.setOnClickPendingIntent(
                R.id.btn_widget_home,
                buildDeepLinkIntent(context, "nadia://smart-home", 103)
            )

            appWidgetManager.updateAppWidget(appWidgetId, views)
        }
    }

    private fun buildDeepLinkIntent(
        context: Context,
        uriString: String,
        requestCode: Int
    ): PendingIntent {
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(uriString)).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        return PendingIntent.getActivity(
            context,
            requestCode,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
    }
}

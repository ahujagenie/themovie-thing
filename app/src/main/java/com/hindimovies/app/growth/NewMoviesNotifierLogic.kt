package com.hindimovies.app.growth

import com.hindimovies.app.data.model.MovieCatalog
import com.hindimovies.app.data.model.NewThisWeek

data class NewMoviesAlert(
    val title: String,
    val body: String,
    val leadMovieId: String
)

data class NewMoviesEvaluation(
    val updatedIds: List<String>,
    val alert: NewMoviesAlert?
)

object NewMoviesNotifierLogic {

    /**
     * Compares [previousIds] against the resolved `New This Week` list in [catalog].
     *
     * When [previousIds] is empty (first baseline sync), records the current list
     * without emitting an alert so opting in never spams existing titles.
     */
    fun evaluate(previousIds: List<String>, catalog: MovieCatalog): NewMoviesEvaluation {
        val currentMovies = NewThisWeek.resolve(catalog)
        if (currentMovies.isEmpty()) {
            return NewMoviesEvaluation(updatedIds = previousIds, alert = null)
        }

        val currentIds = currentMovies.map { it.id }
        if (previousIds.isEmpty()) {
            return NewMoviesEvaluation(updatedIds = currentIds, alert = null)
        }

        val previousSet = previousIds.toSet()
        val addedMovies = currentMovies.filter { it.id !in previousSet }
        if (addedMovies.isEmpty()) {
            return NewMoviesEvaluation(updatedIds = currentIds, alert = null)
        }

        val lead = addedMovies.first()
        val title = if (addedMovies.size == 1) {
            "New This Week: ${lead.title}"
        } else {
            "New This Week: ${lead.title} + ${addedMovies.size - 1} more"
        }
        val body = "Free in Hindi • ${lead.channel} • Tap to watch now"

        return NewMoviesEvaluation(
            updatedIds = currentIds,
            alert = NewMoviesAlert(
                title = title,
                body = body,
                leadMovieId = lead.id
            )
        )
    }
}

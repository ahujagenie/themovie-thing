package com.hindimovies.app.ui.screens.player

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.hindimovies.app.data.model.Movie
import com.hindimovies.app.data.repository.MovieRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * Related titles for the portrait player. Keyed by YouTube id so a new
 * movie does not reuse the previous row.
 */
class PlayerRecommendationsViewModel(
    private val youtubeId: String,
    private val repository: MovieRepository
) : ViewModel() {

    private val _relatedMovies = MutableStateFlow<List<Movie>>(emptyList())
    val relatedMovies: StateFlow<List<Movie>> = _relatedMovies.asStateFlow()

    init {
        load()
    }

    private fun load() {
        viewModelScope.launch {
            val movie = repository.getMovieByYoutubeId(youtubeId) ?: return@launch
            _relatedMovies.value = repository.getRelatedMovies(movie)
        }
    }

    class Factory(
        private val youtubeId: String,
        private val repository: MovieRepository
    ) : ViewModelProvider.Factory {
        @Suppress("UNCHECKED_CAST")
        override fun <T : ViewModel> create(modelClass: Class<T>): T {
            return PlayerRecommendationsViewModel(youtubeId, repository) as T
        }
    }
}
